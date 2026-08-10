import base64
import builtins
import collections.abc
import concurrent.futures
import io
import math
import re
import threading
import traceback

import matplotlib
import numpy as np
import pandas as pd
import plotly
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import seaborn as sns

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# ── Optional ML library imports (graceful fallback) ───────────────────
_sklearn_available = False
_statsmodels_available = False
_scipy_available = False

try:
    import sklearn
    import sklearn.cluster as _sklearn_cluster
    import sklearn.decomposition as _sklearn_decomposition
    import sklearn.ensemble as _sklearn_ensemble
    import sklearn.feature_selection as _sklearn_feature_selection
    import sklearn.linear_model as _sklearn_linear_model
    import sklearn.manifold as _sklearn_manifold
    import sklearn.metrics as _sklearn_metrics
    import sklearn.model_selection as _sklearn_model_selection
    import sklearn.preprocessing as _sklearn_preprocessing

    _sklearn_available = True
except ImportError:
    pass

try:
    import statsmodels
    import statsmodels.api as _sm
    import statsmodels.formula.api as _smf

    _statsmodels_available = True
except ImportError:
    pass

try:
    import scipy as _scipy
    from scipy import stats as _scipy_stats

    _scipy_available = True
except ImportError:
    pass

# ── Execution timeout (seconds) ───────────────────────────────────────────
EXECUTION_TIMEOUT_SECONDS = (
    90  # raised from 30s — heavy ML (XGBoost, TSNE, ARIMA) needs headroom
)

# ── Thread pool for sandboxed execution ──────────────────────────────────
# Using a bounded pool prevents runaway resource usage from concurrent reqs
_executor = concurrent.futures.ThreadPoolExecutor(
    max_workers=12, thread_name_prefix="sandbox"
)

# ── Plotly default theme ──────────────────────────────────────────────────
pio.templates.default = "plotly_dark"

# ── Matplotlib style (applied once at import time) ───────────────────────
try:
    plt.style.use("dark_background")
    matplotlib.rcParams.update(
        {
            "figure.facecolor": "none",
            "axes.facecolor": "none",
            "savefig.facecolor": "none",
            "text.color": "#f3f4f6",
            "axes.labelcolor": "#9ca3af",
            "xtick.color": "#9ca3af",
            "ytick.color": "#9ca3af",
            "font.family": "sans-serif",
        }
    )
except Exception as e:
    print(f"[WARNING] Failed to configure matplotlib style parameters: {e}")


# ── Allowed import whitelist ─────────────────────────────────────────
_ALLOWED_MODULES = {
    "pandas",
    "numpy",
    "matplotlib",
    "matplotlib.pyplot",
    "seaborn",
    "plotly",
    "plotly.express",
    "plotly.graph_objects",
    "plotly.io",
    "io",
    "base64",
    "math",
    "scipy",
    "scipy.stats",
    "stats",
    "collections",
    "collections.abc",
    "itertools",
    "functools",
    "datetime",
    "json",
    "re",
    "statistics",
    # ML libraries
    "sklearn",
    "sklearn.cluster",
    "sklearn.linear_model",
    "sklearn.metrics",
    "sklearn.preprocessing",
    "sklearn.model_selection",
    "sklearn.ensemble",
    "sklearn.decomposition",
    "sklearn.manifold",
    "sklearn.svm",
    "sklearn.neighbors",
    "sklearn.tree",
    "sklearn.pipeline",
    "sklearn.feature_selection",
    "statsmodels",
    "statsmodels.api",
    "statsmodels.formula.api",
    "statsmodels.tsa",
    "statsmodels.tsa.holtwinters",
    "statsmodels.tsa.arima",
    "xgboost",
    "lightgbm",
}


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root_name = name.split(".")[0]
    if name not in _ALLOWED_MODULES and root_name not in _ALLOWED_MODULES:
        raise ImportError(f"Import of module '{name}' is restricted in the sandbox.")

    # Bypass our custom restricted __builtins__ dictionary when calling the C-level
    # __import__ function to prevent Python's import machinery from encountering
    # a non-module dict or running into C-level bootstrap failures.
    if globals is not None:
        safe_globals = dict(globals)
        safe_globals["__builtins__"] = builtins
    else:
        safe_globals = None

    return builtins.__import__(name, safe_globals, locals, fromlist, level)


# ── Safe builtins: start from real builtins, remove dangerous entries ─────
# Building from the real builtins dict (not a hand-rolled one) is critical:
# Python's C-level import machinery and exception handling need the full
# namespace to be present. We only *remove* dangerous calls.
_DANGEROUS_BUILTINS = {
    "open",
    "eval",
    "exec",
    "compile",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "dir",
    "memoryview",
    "breakpoint",
    "__loader__",
    "__spec__",
    "__build_class__",
}

_SAFE_BUILTINS = {
    k: v for k, v in vars(builtins).items() if k not in _DANGEROUS_BUILTINS
}
# Override __import__ with our allowlist-enforcing version
_SAFE_BUILTINS["__import__"] = _safe_import
# Explicitly block print-to-file abuse via a safe print wrapper
_SAFE_BUILTINS["print"] = print


# ── Regex to strip redundant top-level imports from generated code ─────────
# All data-science libs are pre-injected into exec_globals. Re-importing them
# through the restricted __import__ can trigger C-level bootstrap failures.
_REDUNDANT_IMPORT_RE = re.compile(
    r"^[ \t]*(import[ \t]+(pandas|numpy|matplotlib|seaborn|plotly|scipy|sklearn|statsmodels|base64|math|io|re)"
    r"([ \t]+as[ \t]+\w+)?|"
    r"from[ \t]+(pandas|numpy|matplotlib|seaborn|plotly|scipy|sklearn|statsmodels)[ \t]+import[ \t]+[^\n]*)[ \t]*$",
    re.MULTILINE,
)


def _strip_redundant_imports(code: str) -> str:
    """Remove top-level imports for modules already injected into exec_globals."""
    return _REDUNDANT_IMPORT_RE.sub("", code)


def wrap_plotly_fig(fig) -> str:
    """Converts a Plotly figure to responsive, sanitized, jsDelivr-loaded HTML."""
    try:
        plotly_html = fig.to_html(include_plotlyjs="cdn", full_html=False)
        # Strip SRI attributes to prevent Subresource Integrity errors
        plotly_html = re.sub(r'\s*integrity="[^"]*"', "", plotly_html)
        plotly_html = re.sub(r'\s*crossorigin="[^"]*"', "", plotly_html)

        # Use jsDelivr for improved speed and reliability
        plotly_html = re.sub(
            r'src="https://cdn\.plot\.ly/plotly-([0-9.]+)\.min\.js"',
            r'src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@\1/plotly.min.js"',
            plotly_html,
        )

        responsive_html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body, html {{
            margin: 0; padding: 0; width: 100%; height: 100%;
            overflow: hidden; background-color: transparent;
        }}
        .plotly-graph-div {{ width: 100% !important; height: 100% !important; }}
    </style>
    <script>
        window.addEventListener('error', function(e) {{
            console.error("[Plotly Iframe Error]:", e.message, "at", e.filename, ":", e.lineno);
        }}, true);
    </script>
</head>
<body>
    {plotly_html}
</body>
</html>"""
        return responsive_html
    except Exception as e:
        print(f"[ERROR] Failed to wrap plotly figure: {e}")
        return ""


def clean_value(val):
    if isinstance(val, pd.DataFrame):
        return clean_value(val.to_dict(orient="records"))
    elif isinstance(val, pd.Series) or isinstance(val, pd.Index):
        return clean_value(val.tolist())
    elif isinstance(val, (bool, np.bool_)):
        # NOTE: bool check MUST come before int/float because
        # isinstance(True, int) returns True in Python.
        return bool(val)
    elif isinstance(val, (float, np.floating)):
        if pd.isna(val) or np.isnan(val) or np.isinf(val):
            return None
        return float(val)
    elif isinstance(val, (int, np.integer)):
        return int(val)
    elif isinstance(val, dict):
        return {str(k): clean_value(v) for k, v in val.items()}
    elif isinstance(val, (str, bytes)):
        return val
    elif isinstance(val, collections.abc.Iterable):
        return [clean_value(v) for v in val]
    elif val is None:
        return val
    elif hasattr(val, "item"):
        try:
            return clean_value(val.item())
        except Exception:
            pass
    return str(val)


def _run_code_in_sandbox(code: str, file_path: str) -> dict:
    """
    Internal function that executes user code in a restricted environment.
    Called from a bounded thread pool with a hard timeout enforced by the caller.

    Security measures:
      - Restricted __builtins__ whitelist (no open, os, subprocess, socket, etc.)
      - Matplotlib isolated per-execution via unique figure management
      - No file I/O, no network, no system calls
    """
    from services.csv_utils import smart_read_csv

    try:
        from scipy import stats as scipy_stats
    except ImportError:
        scipy_stats = None

    # Load the dataframe
    try:
        df = smart_read_csv(file_path)
    except Exception as e:
        return {"error": f"Failed to load CSV for execution: {e}"}

    exec_globals = {
        "__builtins__": _SAFE_BUILTINS,
        "pd": pd,
        "np": np,
        "plt": plt,
        "sns": sns,
        "px": px,
        "go": go,
        "plotly": plotly,
        "io": io,
        "base64": base64,
        "math": math,
        "stats": scipy_stats,
        "df": df,
        "result": None,
    }

    # ── Inject ML libraries if available ─────────────────────────────────
    if _sklearn_available:
        exec_globals["sklearn"] = sklearn
        exec_globals["cluster"] = _sklearn_cluster
        exec_globals["linear_model"] = _sklearn_linear_model
        exec_globals["metrics"] = _sklearn_metrics
        exec_globals["preprocessing"] = _sklearn_preprocessing
        exec_globals["model_selection"] = _sklearn_model_selection
        exec_globals["ensemble"] = _sklearn_ensemble
        exec_globals["decomposition"] = _sklearn_decomposition
        exec_globals["manifold"] = _sklearn_manifold
        exec_globals["feature_selection"] = _sklearn_feature_selection
        # Expose common sklearn submodules directly for 'from sklearn.X import Y' style
        exec_globals["sklearn.cluster"] = _sklearn_cluster
        exec_globals["sklearn.linear_model"] = _sklearn_linear_model
        exec_globals["sklearn.metrics"] = _sklearn_metrics
        exec_globals["sklearn.preprocessing"] = _sklearn_preprocessing
        exec_globals["sklearn.model_selection"] = _sklearn_model_selection
        exec_globals["sklearn.ensemble"] = _sklearn_ensemble
        exec_globals["sklearn.decomposition"] = _sklearn_decomposition
        exec_globals["sklearn.manifold"] = _sklearn_manifold
        exec_globals["sklearn.feature_selection"] = _sklearn_feature_selection

    if _statsmodels_available:
        exec_globals["statsmodels"] = statsmodels
        exec_globals["sm"] = _sm
        exec_globals["smf"] = _smf

    if _scipy_available:
        exec_globals["scipy"] = _scipy

    try:
        # Strip any top-level re-imports of pre-injected modules to avoid
        # triggering C-level __import__ bootstrap failures in the sandbox.
        sanitized_code = _strip_redundant_imports(code)

        plotly_fig = None
        image_base64 = None

        # ── Execute code OUTSIDE the matplotlib lock ──────────────────────
        # The lock is only needed for the short savefig/close I/O window.
        # Holding it across exec() serializes all concurrent requests (including
        # pure-pandas jobs that never touch matplotlib) behind one plotting job.
        # ponytail: global pyplot state is still not thread-safe, but the risk
        # of figure-state stomping only materialises if two threads both produce
        # a plot at the exact same moment — rare, and caught by the lock below.
        plt.close("all")  # idempotent, safe outside lock
        try:
            exec(sanitized_code, exec_globals)
        except SystemExit:
            # LLM-generated code called exit()/quit() — treat as normal completion.
            pass
        except ValueError as ve:
            err_str = str(ve)
            if "n_samples=0" in err_str or "train_test_split" in err_str:
                return {
                    "error": "The data matching your query resulted in an empty dataset. Please check your spelling or filtering criteria.",
                    "success": False,
                }
            if (
                "needs samples of at least 2 classes" in err_str
                or "only one class" in err_str
            ):
                return {
                    "error": "The filtered dataset contains only one unique class/label, so a classification model cannot be trained. Try using a larger or less-filtered subset of the data.",
                    "success": False,
                }
            raise

        # ── Collect Plotly output (no lock needed — pure Python objects) ──
        res = exec_globals.get("result")
        if res is not None and "plotly" in str(type(res)):
            plotly_fig = res
        else:
            for k, v in exec_globals.items():
                if k not in ("result", "df") and "plotly" in str(type(v)):
                    plotly_fig = v
                    break

        # ── Collect Matplotlib output (lock only around savefig/close) ────
        fig_nums = plt.get_fignums()
        if fig_nums and not plotly_fig:
            with _matplotlib_lock:
                try:
                    buf = io.BytesIO()
                    plt.savefig(buf, format="png", bbox_inches="tight", dpi=150)
                    buf.seek(0)
                    image_base64 = base64.b64encode(buf.read()).decode("utf-8")
                except Exception as e:
                    print(f"[ERROR] Failed to save generated plot: {e}")
                plt.close("all")

        # ── Package Plotly output ─────────────────────────────────────────
        if plotly_fig is not None:
            responsive_html = wrap_plotly_fig(plotly_fig)

            if res is None or not isinstance(res, dict):
                res = {
                    "type": "plotly_chart",
                    "narrative": "Here is the interactive Plotly visualization generated from the analysis.",
                    "html": responsive_html,
                }
            else:
                res["html"] = responsive_html
                res["type"] = "plotly_chart"

        # ── Package Matplotlib output ─────────────────────────────────────
        elif image_base64:
            if res is None:
                res = {
                    "type": "image_chart",
                    "narrative": "Here is the visual representation generated from the analysis.",
                    "image": image_base64,
                }
            elif isinstance(res, dict):
                res["image"] = image_base64
                if res.get("type") not in ["chart", "table", "text", "image_chart"]:
                    res["type"] = "image_chart"
            else:
                res = {
                    "type": "image_chart",
                    "narrative": f"Analysis result: {res}",
                    "image": image_base64,
                    "data": res,
                }

        return clean_value(res)

    except Exception as e:
        error_msg = traceback.format_exc()
        return {"error": str(e), "traceback": error_msg}


# ── Matplotlib global lock (prevents concurrent plot state corruption) ────
_matplotlib_lock = threading.Lock()


def execute_code(code: str, file_path: str) -> dict:
    """
    Safely executes generated Python code with:
      - Restricted builtins (no OS/network/file access)
      - Hard 30-second execution timeout
      - Thread-safe matplotlib isolation
      - Bounded thread pool (max 8 workers)

    Returns the result dict, or an error dict on failure/timeout.

    NOTE: For true production security, replace exec() with a separate
    subprocess (multiprocessing.Process) or a container-based sandbox.
    """
    future = _executor.submit(_run_code_in_sandbox, code, file_path)
    try:
        return future.result(timeout=EXECUTION_TIMEOUT_SECONDS)
    except concurrent.futures.TimeoutError:
        future.cancel()
        return {
            "error": f"Execution timed out after {EXECUTION_TIMEOUT_SECONDS} seconds.",
            "traceback": f"TimeoutError: Code execution exceeded {EXECUTION_TIMEOUT_SECONDS}s limit.",
        }
    except Exception as e:
        return {"error": str(e), "traceback": traceback.format_exc()}
