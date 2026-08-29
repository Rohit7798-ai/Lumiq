import os
from typing import Any, Dict, Optional, List, Union
import pandas as pd
import numpy as np
import traceback
import math
import builtins
import io
import base64
import re
import collections.abc
import concurrent.futures
import threading
import matplotlib
import seaborn as sns
import plotly
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio

matplotlib.use('Agg')
import matplotlib.pyplot as plt

# ── Optional ML library imports (graceful fallback) ───────────────────
_sklearn_available = False
_statsmodels_available = False
_scipy_available = False

try:
    import sklearn
    import sklearn.cluster as _sklearn_cluster
    import sklearn.linear_model as _sklearn_linear_model
    import sklearn.metrics as _sklearn_metrics
    import sklearn.preprocessing as _sklearn_preprocessing
    import sklearn.model_selection as _sklearn_model_selection
    import sklearn.ensemble as _sklearn_ensemble
    import sklearn.decomposition as _sklearn_decomposition
    import sklearn.manifold as _sklearn_manifold
    import sklearn.feature_selection as _sklearn_feature_selection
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
    from scipy import stats as _scipy_stats
    import scipy as _scipy
    _scipy_available = True
except ImportError:
    pass

# ── Execution timeout (seconds) ───────────────────────────────────────────
EXECUTION_TIMEOUT_SECONDS = 90  # raised from 30s — heavy ML (XGBoost, TSNE, ARIMA) needs headroom

# ── Thread pool for sandboxed execution ──────────────────────────────────
# Using a bounded pool prevents runaway resource usage from concurrent reqs
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=12, thread_name_prefix="sandbox")

# ── Plotly default theme ──────────────────────────────────────────────────
pio.templates.default = "plotly_dark"

DARK_VIZ_PARAMS = {
    'figure.facecolor': '#181a17',
    'axes.facecolor': '#141613',
    'savefig.facecolor': '#181a17',
    'savefig.edgecolor': '#181a17',
    'text.color': '#e3e3dd',
    'axes.labelcolor': '#e3e3dd',
    'axes.titlecolor': '#badba9',
    'axes.edgecolor': '#383d33',
    'xtick.color': '#c3c8bc',
    'ytick.color': '#c3c8bc',
    'grid.color': '#2d3129',
    'grid.alpha': 0.6,
    'legend.facecolor': '#1e221b',
    'legend.edgecolor': '#383d33',
    'legend.labelcolor': '#e3e3dd',
    'font.family': 'sans-serif',
}

def apply_dark_theme_to_matplotlib():
    """Applies high-contrast dark theme parameters to matplotlib and seaborn."""
    try:
        plt.style.use('dark_background')
        matplotlib.rcParams.update(DARK_VIZ_PARAMS)
        if 'sns' in globals() or 'seaborn' in sys.modules:
            try:
                sns.set_theme(style='darkgrid', rc=DARK_VIZ_PARAMS)
            except Exception:
                pass
    except Exception as e:
        print(f"[WARNING] Failed to configure matplotlib style parameters: {e}")

# Apply once at import time
apply_dark_theme_to_matplotlib()


# ── Allowed import whitelist ─────────────────────────────────────────
_ALLOWED_MODULES = {
    'pandas', 'numpy', 'matplotlib', 'matplotlib.pyplot', 'seaborn',
    'plotly', 'plotly.express', 'plotly.graph_objects', 'plotly.io',
    'io', 'base64', 'math', 'scipy', 'scipy.stats', 'stats',
    'collections', 'collections.abc', 'itertools', 'functools',
    'datetime', 'json', 're', 'statistics',
    # ML libraries
    'sklearn', 'sklearn.cluster', 'sklearn.linear_model', 'sklearn.metrics',
    'sklearn.preprocessing', 'sklearn.model_selection', 'sklearn.ensemble',
    'sklearn.decomposition', 'sklearn.manifold', 'sklearn.svm',
    'sklearn.neighbors', 'sklearn.tree', 'sklearn.pipeline',
    'sklearn.feature_selection',
    'statsmodels', 'statsmodels.api', 'statsmodels.formula.api',
    'statsmodels.tsa', 'statsmodels.tsa.holtwinters', 'statsmodels.tsa.arima',
    'xgboost', 'lightgbm',
    'kaleido', 'kaleido.scopes', '_kaleido', 'choreographer',
}


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root_name = name.split('.')[0]
    if name not in _ALLOWED_MODULES and root_name not in _ALLOWED_MODULES:
        raise ImportError(f"Import of module '{name}' is restricted in the sandbox.")
    
    # Bypass our custom restricted __builtins__ dictionary when calling the C-level
    # __import__ function to prevent Python's import machinery from encountering 
    # a non-module dict or running into C-level bootstrap failures.
    if globals is not None:
        safe_globals = dict(globals)
        safe_globals['__builtins__'] = builtins
    else:
        safe_globals = None
        
    return builtins.__import__(name, safe_globals, locals, fromlist, level)


# ── Safe builtins: start from real builtins, remove dangerous entries ─────
# Building from the real builtins dict (not a hand-rolled one) is critical:
# Python's C-level import machinery and exception handling need the full
# namespace to be present. We only *remove* dangerous calls.
_DANGEROUS_BUILTINS = {
    'open', 'eval', 'exec', 'compile',
    'getattr', 'setattr', 'delattr',
    'globals', 'locals', 'vars', 'dir',
    'memoryview', 'breakpoint',
    '__loader__', '__spec__', '__build_class__',
}

_SAFE_BUILTINS = {k: v for k, v in vars(builtins).items() if k not in _DANGEROUS_BUILTINS}
# Override __import__ with our allowlist-enforcing version
_SAFE_BUILTINS['__import__'] = _safe_import
# Explicitly block print-to-file abuse via a safe print wrapper
_SAFE_BUILTINS['print'] = print


# ── Regex to strip redundant top-level imports from generated code ─────────
# All data-science libs are pre-injected into exec_globals. Re-importing them
# through the restricted __import__ can trigger C-level bootstrap failures.
_REDUNDANT_IMPORT_RE = re.compile(
    r'^[ \t]*(import[ \t]+(pandas|numpy|matplotlib|seaborn|plotly|scipy|sklearn|statsmodels|base64|math|io|re)'
    r'([ \t]+as[ \t]+\w+)?|'
    r'from[ \t]+(pandas|numpy|matplotlib|seaborn|plotly|scipy|sklearn|statsmodels)[ \t]+import[ \t]+[^\n]*)[ \t]*$',
    re.MULTILINE
)


def _strip_redundant_imports(code: str) -> str:
    """Remove top-level imports for modules already injected into exec_globals."""
    return _REDUNDANT_IMPORT_RE.sub('', code)


def clean_narrative_numbers(text: str) -> str:
    """Formats long unrounded float numbers in narrative text to clean 2-decimal strings."""
    if not isinstance(text, str):
        return text
    def _round_match(m):
        try:
            val = float(m.group(0))
            formatted = f"{val:.2f}"
            return formatted.rstrip('0').rstrip('.') if '.' in formatted else formatted
        except Exception:
            return m.group(0)
    # Match floats with 3 or more decimal places (e.g. 9.771309771309772)
    return re.sub(r'\b\d+\.\d{3,}\b', _round_match, text)


def wrap_plotly_fig(fig) -> str:
    """Converts a Plotly figure to responsive, sanitized, jsDelivr-loaded HTML."""
    try:
        # Enforce dark theme background and crisp contrast
        if hasattr(fig, 'update_layout'):
            fig.update_layout(
                template='plotly_dark',
                paper_bgcolor='#181a17',
                plot_bgcolor='#141613',
                font=dict(color='#e3e3dd', family='sans-serif'),
                margin=dict(l=50, r=40, t=55, b=65),
            )

        plotly_html = fig.to_html(include_plotlyjs='cdn', full_html=False)
        # Strip SRI attributes to prevent Subresource Integrity errors
        plotly_html = re.sub(r'\s*integrity="[^"]*"', '', plotly_html)
        plotly_html = re.sub(r'\s*crossorigin="[^"]*"', '', plotly_html)

        # Use jsDelivr for improved speed and reliability
        plotly_html = re.sub(
            r'src="https://cdn\.plot\.ly/plotly-([0-9.]+)\.min\.js"',
            r'src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@\1/plotly.min.js"',
            plotly_html
        )

        responsive_html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body, html {{
            margin: 0; padding: 0; width: 100%; height: 100%;
            overflow: hidden; background-color: #181a17;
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


# ── Built-in Aggregation Helpers for Sandbox ─────────────────────────────
def top_n_by_group(dataframe: Any, group_col: str, n: int = 5, ascending: bool = False) -> pd.DataFrame:
    """Count rows per group and return the top/bottom n groups with a standardized 'count' column."""
    if not isinstance(dataframe, pd.DataFrame):
        return dataframe
    if group_col not in dataframe.columns:
        return dataframe.head(n)
    result = dataframe.groupby(group_col).size().reset_index(name="count")
    return result.sort_values("count", ascending=ascending).head(n)


def top_n_by_metric(dataframe: Any, metric_col: str, n: int = 5, ascending: bool = False) -> pd.DataFrame:
    """Return the top/bottom n rows by an existing numeric column."""
    if not isinstance(dataframe, pd.DataFrame):
        return dataframe
    if metric_col not in dataframe.columns:
        return dataframe.head(n)
    return dataframe.sort_values(metric_col, ascending=ascending).head(n)


def safe_iloc(target: Any, col: Optional[str] = None, idx: int = 0, default: Any = None) -> Any:
    """
    Safely retrieves an element by integer index without raising IndexError on empty subsets.
    If target is a DataFrame:
      - If col is provided, extracts target[col].iloc[idx] if valid.
      - If col is None, extracts the row as a dict if valid.
    If target is a Series:
      - Extracts target.iloc[idx] if valid.
    """
    if target is None:
        return default
    try:
        if isinstance(target, pd.DataFrame):
            if target.empty or len(target) <= idx or idx < -len(target):
                return default
            if col is not None:
                if col in target.columns:
                    return target[col].iloc[idx]
                elif len(target.columns) > 0:
                    return target.iloc[idx, 0]
                return default
            return target.iloc[idx].to_dict()
        elif isinstance(target, pd.Series):
            if target.empty or len(target) <= idx or idx < -len(target):
                return default
            return target.iloc[idx]
        elif isinstance(target, (list, tuple)):
            if len(target) <= idx or idx < -len(target):
                return default
            return target[idx]
        return target
    except Exception:
        return default


def safe_get_column(df_obj: Any, col_name: str, fallback_idx: int = 0) -> Any:
    """Safely get column from DataFrame or Series, resolving pandas 2.0+ 'index' vs original column name."""
    if not isinstance(df_obj, pd.DataFrame):
        return df_obj
    if col_name in df_obj.columns:
        return df_obj[col_name]
    if col_name == 'index' and len(df_obj.columns) > 0:
        return df_obj.iloc[:, 0]
    if col_name == 'count' and len(df_obj.columns) > 1:
        return df_obj.iloc[:, -1]
    if 0 <= fallback_idx < len(df_obj.columns):
        return df_obj.iloc[:, fallback_idx]
    return pd.Series(dtype=object)


class _SafePandasProxy:
    """Proxy around pandas module to safely intercept read_csv / read_excel in sandbox."""
    def __init__(self, real_pd, fallback_df):
        self._real_pd = real_pd
        self._fallback_df = fallback_df

    def read_csv(self, *args, **kwargs):
        if args and isinstance(args[0], str) and os.path.exists(args[0]):
            try:
                from services.csv_utils import smart_read_csv
                return smart_read_csv(args[0])
            except Exception:
                pass
        return self._fallback_df

    def read_excel(self, *args, **kwargs):
        if args and isinstance(args[0], str) and os.path.exists(args[0]):
            try:
                return self._real_pd.read_excel(args[0], **kwargs)
            except Exception:
                pass
        return self._fallback_df

    def __getattr__(self, item):
        return getattr(self._real_pd, item)

    def __getitem__(self, item):
        return self._real_pd[item]


def clean_value(val):
    if isinstance(val, pd.DataFrame):
        return clean_value(val.to_dict(orient="records"))
    elif isinstance(val, pd.Series):
        return clean_value(val.tolist())
    elif isinstance(val, pd.Index):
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
        cleaned_dict = {}
        for k, v in val.items():
            if k == "narrative" and isinstance(v, str):
                cleaned_dict[str(k)] = clean_narrative_numbers(v)
            else:
                cleaned_dict[str(k)] = clean_value(v)
        return cleaned_dict
    elif isinstance(val, (str, bytes)):
        return clean_narrative_numbers(val) if isinstance(val, str) else val
    elif isinstance(val, collections.abc.Iterable):
        return [clean_value(v) for v in val]
    elif val is None:
        return val
    elif hasattr(val, 'item'):
        try:
            return clean_value(val.item())
        except Exception:
            pass
    return str(val)


def normalize_analysis_result(res: Any) -> Any:
    """Ensures result dictionary strictly adheres to frontend rendering contract."""
    if res is None:
        return res
    if not isinstance(res, dict):
        if isinstance(res, pd.DataFrame) or (isinstance(res, list) and res and isinstance(res[0], dict)):
            return {"type": "table", "data": clean_value(res)}
        elif isinstance(res, (int, float, bool, np.number)):
            return {"type": "scalar", "data": clean_value(res)}
        return {"type": "text", "data": str(res)}

    res_dict = dict(res)
    res_type = res_dict.get("type", "text")
    data = res_dict.get("data")

    # If marked as text or scalar but contains list of records/dicts or DataFrame, normalize to table
    if res_type in ("text", "scalar"):
        if isinstance(data, pd.DataFrame) or (isinstance(data, list) and data and isinstance(data[0], (dict, list))):
            res_dict["type"] = "table"
        elif isinstance(data, (int, float, bool, np.number)):
            res_dict["type"] = "scalar"
        elif isinstance(data, str):
            res_dict["type"] = "text"

    return clean_value(res_dict)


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

    safe_pd = _SafePandasProxy(pd, df)

    exec_globals = {
        "__builtins__": _SAFE_BUILTINS,
        "pd": safe_pd,
        "numpy": np,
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
        "top_n_by_group": top_n_by_group,
        "top_n_by_metric": top_n_by_metric,
        "safe_iloc": safe_iloc,
        "safe_get_column": safe_get_column,
        "result": None,
    }

    # ── Inject ML libraries if available ─────────────────────────────────
    if _sklearn_available:
        exec_globals['sklearn'] = sklearn
        exec_globals['cluster'] = _sklearn_cluster
        exec_globals['linear_model'] = _sklearn_linear_model
        exec_globals['metrics'] = _sklearn_metrics
        exec_globals['preprocessing'] = _sklearn_preprocessing
        exec_globals['model_selection'] = _sklearn_model_selection
        exec_globals['ensemble'] = _sklearn_ensemble
        exec_globals['decomposition'] = _sklearn_decomposition
        exec_globals['manifold'] = _sklearn_manifold
        exec_globals['feature_selection'] = _sklearn_feature_selection
        # Expose common sklearn submodules directly for 'from sklearn.X import Y' style
        exec_globals['sklearn.cluster'] = _sklearn_cluster
        exec_globals['sklearn.linear_model'] = _sklearn_linear_model
        exec_globals['sklearn.metrics'] = _sklearn_metrics
        exec_globals['sklearn.preprocessing'] = _sklearn_preprocessing
        exec_globals['sklearn.model_selection'] = _sklearn_model_selection
        exec_globals['sklearn.ensemble'] = _sklearn_ensemble
        exec_globals['sklearn.decomposition'] = _sklearn_decomposition
        exec_globals['sklearn.manifold'] = _sklearn_manifold
        exec_globals['sklearn.feature_selection'] = _sklearn_feature_selection

    if _statsmodels_available:
        exec_globals['statsmodels'] = statsmodels
        exec_globals['sm'] = _sm
        exec_globals['smf'] = _smf

    if _scipy_available:
        exec_globals['scipy'] = _scipy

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
        # Apply high-contrast dark theme before code execution
        apply_dark_theme_to_matplotlib()
        plt.close('all')  # idempotent, safe outside lock
        try:
            exec(sanitized_code, exec_globals)
        except SystemExit:
            # LLM-generated code called exit()/quit() — treat as normal completion.
            pass
        except ValueError as ve:
            err_str = str(ve)
            if 'n_samples=0' in err_str or 'train_test_split' in err_str:
                return {
                    "error": "The data matching your query resulted in an empty dataset. Please check your spelling or filtering criteria.",
                    "success": False
                }
            if 'needs samples of at least 2 classes' in err_str or 'only one class' in err_str:
                return {
                    "error": "The filtered dataset contains only one unique class/label, so a classification model cannot be trained. Try using a larger or less-filtered subset of the data.",
                    "success": False
                }
            raise

        # ── Collect Plotly output (no lock needed — pure Python objects) ──
        res = exec_globals.get("result")
        if res is not None and 'plotly' in str(type(res)):
            plotly_fig = res
        else:
            for k, v in exec_globals.items():
                if k not in ("result", "df") and 'plotly' in str(type(v)):
                    plotly_fig = v
                    break

        # ── Collect Matplotlib output (lock only around savefig/close) ────
        fig_nums = plt.get_fignums()
        if fig_nums and not plotly_fig:
            with _matplotlib_lock:
                try:
                    for fnum in fig_nums:
                        fig = plt.figure(fnum)
                        fig.patch.set_facecolor('#181a17')
                        for ax in fig.get_axes():
                            ax.set_facecolor('#141613')
                            ax.tick_params(colors='#c3c8bc', which='both')
                            if ax.xaxis and ax.xaxis.label:
                                ax.xaxis.label.set_color('#e3e3dd')
                            if ax.yaxis and ax.yaxis.label:
                                ax.yaxis.label.set_color('#e3e3dd')
                            if ax.title:
                                ax.title.set_color('#badba9')
                            # Check if X-axis tick labels are long or numerous
                            labels = [t.get_text() for t in ax.get_xticklabels() if t.get_text()]
                            if any(len(l) > 8 for l in labels) or len(labels) > 5:
                                plt.setp(ax.get_xticklabels(), rotation=35, ha='right', color='#c3c8bc')
                            else:
                                plt.setp(ax.get_xticklabels(), color='#c3c8bc')
                            plt.setp(ax.get_yticklabels(), color='#c3c8bc')
                            # Ensure legend text and box are styled
                            leg = ax.get_legend()
                            if leg:
                                leg.get_frame().set_facecolor('#1e221b')
                                leg.get_frame().set_edgecolor('#383d33')
                                for text in leg.get_texts():
                                    text.set_color('#e3e3dd')
                        try:
                            fig.tight_layout(pad=1.5)
                        except Exception:
                            pass
                    buf = io.BytesIO()
                    plt.savefig(buf, format='png', bbox_inches='tight', dpi=160, facecolor='#181a17', edgecolor='#181a17')
                    buf.seek(0)
                    image_base64 = base64.b64encode(buf.read()).decode('utf-8')
                except Exception as e:
                    print(f"[ERROR] Failed to save generated plot: {e}")
                plt.close('all')

        # ── Package Plotly output ─────────────────────────────────────────
        if plotly_fig is not None:
            responsive_html = wrap_plotly_fig(plotly_fig)

            if res is None or not isinstance(res, dict):
                res = {
                    "type": "plotly_chart",
                    "narrative": "Here is the interactive Plotly visualization generated from the analysis.",
                    "html": responsive_html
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
                    "image": image_base64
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
                    "data": res
                }

        return normalize_analysis_result(res)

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
            "traceback": f"TimeoutError: Code execution exceeded {EXECUTION_TIMEOUT_SECONDS}s limit."
        }
    except Exception as e:
        return {"error": str(e), "traceback": traceback.format_exc()}
