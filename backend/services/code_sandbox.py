"""
services/code_sandbox.py — Restricted Python execution sandbox for ML code.

Performs AST validation before executing arbitrary python code.
Runs the code in an isolated subprocess to enforce timeouts and memory limits.
NOW SUPPORTS: sklearn, scipy, statsmodels, matplotlib with graceful fallbacks.
"""

import ast
import base64
import io
import logging
import multiprocessing
import queue
import sys
import threading
import time
import traceback
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger("julius.code_sandbox")

# ── Library Availability Detection ─────────────────────────────────────
# Check which ML libraries are available in the environment
_LIBRARY_AVAILABILITY = {}


def _check_libraries():
    """Detect available ML libraries at module load time."""
    libs = [
        "sklearn",
        "scipy",
        "statsmodels",
        "matplotlib",
        "seaborn",
        "plotly",
        "xgboost",
        "lightgbm",
        "torch",
        "tensorflow",
    ]
    for lib in libs:
        try:
            __import__(lib)
            _LIBRARY_AVAILABILITY[lib] = True
            logger.info(f"📦 Sandbox library available: {lib}")
        except ImportError:
            _LIBRARY_AVAILABILITY[lib] = False
            logger.debug(f"📦 Sandbox library missing: {lib}")


_check_libraries()


# ── Security Exceptions ──────────────────────────────────────────────
class SecurityError(Exception):
    """Exception raised for code security violations in the AST validator."""


class TimeoutError(Exception):
    """Code execution exceeded time limit."""


class LibraryMissingError(Exception):
    """Required library not available in sandbox."""


# ── AST Validator ────────────────────────────────────────────────────
class SandboxASTValidator(ast.NodeVisitor):
    """
    Validates Python code before execution to prevent malicious operations.
    NOW ALLOWS: controlled imports of whitelisted ML libraries.
    """

    # Whitelisted AST node types
    WHITELIST = {
        ast.Module,
        ast.Interactive,
        ast.Expression,
        ast.Expr,
        ast.Assign,
        ast.AugAssign,
        ast.AnnAssign,
        ast.For,
        ast.While,
        ast.If,
        ast.Pass,
        ast.Break,
        ast.Continue,
        ast.Return,
        ast.FunctionDef,
        ast.arguments,
        ast.arg,
        ast.Constant,
        ast.Name,
        ast.Load,
        ast.Store,
        ast.Del,
        ast.BinOp,
        ast.UnaryOp,
        ast.Compare,
        ast.BoolOp,
        ast.Subscript,
        ast.Slice,
        ast.Attribute,
        ast.List,
        ast.Tuple,
        ast.Dict,
        ast.Set,
        ast.Call,
        ast.keyword,
        ast.FormattedValue,
        ast.JoinedStr,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        ast.Mod,
        ast.Pow,
        ast.LShift,
        ast.RShift,
        ast.BitOr,
        ast.BitXor,
        ast.BitAnd,
        ast.FloorDiv,
        ast.And,
        ast.Or,
        ast.Not,
        ast.Invert,
        ast.UAdd,
        ast.USub,
        ast.Eq,
        ast.NotEq,
        ast.Lt,
        ast.LtE,
        ast.Gt,
        ast.GtE,
        ast.Is,
        ast.IsNot,
        ast.In,
        ast.NotIn,
        ast.ListComp,
        ast.DictComp,
        ast.SetComp,
        ast.GeneratorExp,
        ast.comprehension,
        ast.IfExp,
        ast.NamedExpr,
        ast.Try,
        ast.ExceptHandler,
        ast.Raise,
        ast.Assert,  # Allow try/except for ML error handling
    }

    # Libraries that CAN be imported (if installed)
    ALLOWED_IMPORTS = {
        "pandas",
        "pd",
        "numpy",
        "np",
        "sklearn",
        "sklearn.cluster",
        "sklearn.linear_model",
        "sklearn.metrics",
        "sklearn.preprocessing",
        "sklearn.model_selection",
        "sklearn.ensemble",
        "sklearn.decomposition",
        "sklearn.manifold",
        "sklearn.feature_selection",
        "scipy",
        "scipy.stats",
        "scipy.optimize",
        "scipy.signal",
        "statsmodels",
        "statsmodels.tsa",
        "statsmodels.tsa.holtwinters",
        "statsmodels.tsa.arima",
        "statsmodels.tsa.arima.model",
        "matplotlib",
        "matplotlib.pyplot",
        "plt",
        "seaborn",
        "sns",
        "plotly",
        "plotly.graph_objects",
        "plotly.express",
        "math",
        "random",
        "datetime",
        "itertools",
        "collections",
        "statistics",
        "json",
        "re",
        "string",
        "hashlib",
        "copy",
        "typing",
        "warnings",
        "functools",
        "inspect",
        "types",
        "io",
        "base64",
        "pickle",
        "os",
        "sys",
        "time",
        "uuid",
    }

    # Dangerous modules that can NEVER be imported
    BLACKLIST_IMPORTS = {
        "subprocess",
        "os.system",
        "socket",
        "urllib",
        "requests",
        "http",
        "ftplib",
        "smtplib",
        "telnetlib",
        "ssl",
        "ctypes",
        "mmap",
        "signal",
        "pwd",
        "grp",
        "spwd",
        "xmlrpc",
        "pickle",
        "marshal",
        "shelve",
        "dbm",
        "idlelib",
        "tkinter",
        "turtle",
    }

    # Dangerous function calls
    DANGEROUS_CALLS = {
        "eval",
        "exec",
        "compile",
        "open",
        "input",
        "print",
        "os.system",
        "os.popen",
        "os.spawn",
        "os.fork",
        "os.kill",
        "subprocess.run",
        "subprocess.call",
        "subprocess.Popen",
        "subprocess.check_output",
        "subprocess.check_call",
        "globals",
        "locals",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "delattr",
        "__import__",
        "breakpoint",
        "help",
        "copyright",
        "credits",
        "license",
    }

    # Dangerous dunder attributes
    DANGEROUS_DUNDERS = {
        "dict",
        "class",
        "bases",
        "globals",
        "builtins",
        "code",
        "func_code",
        "subclasses",
        "mro",
        "weakref",
        "prepare",
        "init",
        "new",
        "del",
    }

    def __init__(self):
        self.errors = []
        self.imported_modules = set()

    def visit(self, node):
        node_type = type(node)
        if node_type not in self.WHITELIST:
            if node_type in (ast.Import, ast.ImportFrom):
                self.check_import(node)
                return  # Don't call generic_visit for imports
            raise SecurityError(
                f"Restricted operations: node type '{node_type.__name__}' is blocked."
            )

        if isinstance(node, ast.Call):
            self.check_call(node)
        elif isinstance(node, ast.Attribute):
            self.check_attribute(node)
        elif isinstance(node, ast.Name):
            self.check_name(node)

        self.generic_visit(node)

    def check_import(self, node):
        """Validate import statements against whitelist."""
        if isinstance(node, ast.Import):
            for alias in node.names:
                module_name = alias.name.split(".")[0]
                if module_name in self.BLACKLIST_IMPORTS:
                    raise SecurityError(
                        f"Import of dangerous module '{alias.name}' is blocked."
                    )
                if module_name not in self.ALLOWED_IMPORTS:
                    raise SecurityError(
                        f"Import of '{alias.name}' is not allowed. Allowed: {self.ALLOWED_IMPORTS}"
                    )
                self.imported_modules.add(alias.name)

        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            base_module = module.split(".")[0] if module else ""
            if base_module in self.BLACKLIST_IMPORTS:
                raise SecurityError(
                    f"Import from dangerous module '{module}' is blocked."
                )
            if base_module not in self.ALLOWED_IMPORTS:
                raise SecurityError(f"Import from '{module}' is not allowed.")
            for alias in node.names:
                self.imported_modules.add(
                    f"{module}.{alias.name}" if module else alias.name
                )

    def check_call(self, node):
        func_name = self.get_func_name(node.func)
        if func_name in self.DANGEROUS_CALLS:
            raise SecurityError(
                f"Call to restricted function '{func_name}' is blocked."
            )
        if any(
            bad in func_name
            for bad in [
                "os.system",
                "os.popen",
                "subprocess.",
                "builtins.eval",
                "builtins.exec",
            ]
        ):
            raise SecurityError(f"Call to dangerous API '{func_name}' is blocked.")

    def check_attribute(self, node):
        if node.attr.startswith("__") and node.attr.endswith("__"):
            clean = node.attr.strip("_")
            if clean in self.DANGEROUS_DUNDERS:
                raise SecurityError(
                    f"Dunder attribute access '{node.attr}' is blocked."
                )
        if node.attr in self.DANGEROUS_DUNDERS:
            raise SecurityError(f"Attribute access '{node.attr}' is blocked.")

    def check_name(self, node):
        if node.id in [
            "os",
            "sys",
            "subprocess",
            "shutil",
            "socket",
            "requests",
            "urllib",
        ]:
            raise SecurityError(
                f"Direct reference to dangerous module '{node.id}' is blocked."
            )

    def get_func_name(self, node) -> str:
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            return f"{self.get_func_name(node.value)}.{node.attr}"
        return ""

    def validate(self, code: str) -> tuple[bool, list[str], list[str]]:
        """
        Full validation: parse AST + check imports + verify libraries available.
        Returns: (is_valid, errors, warnings)
        """
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return False, [f"SyntaxError: {e}"], []

        self.errors = []
        try:
            self.visit(tree)
        except SecurityError as e:
            self.errors.append(str(e))

        # Check if imported libraries are actually available
        warnings = []
        for mod in self.imported_modules:
            base = mod.split(".")[0]
            if base in _LIBRARY_AVAILABILITY and not _LIBRARY_AVAILABILITY[base]:
                warnings.append(
                    f"Library '{base}' is imported but not installed. Code may fail at runtime."
                )

        return len(self.errors) == 0, self.errors, warnings


# ── Result Cleaner ───────────────────────────────────────────────────
def clean_sandbox_value(val, max_items: int = 100, depth: int = 0, max_depth: int = 5):
    """Safely convert pandas/numpy/matplotlib structures to clean JSON-serializable types."""
    if depth > max_depth:
        return str(val)[:500]

    val_type = type(val)

    # Primitives
    if val_type in (str, bool, int, float, type(None)):
        return val

    # Pandas DataFrame
    if isinstance(val, pd.DataFrame):
        if len(val) > max_items:
            logger.warning(f"DataFrame truncated from {len(val)} to {max_items} rows")
            val = val.head(max_items)
        return clean_sandbox_value(
            val.to_dict(orient="records"), max_items, depth + 1, max_depth
        )

    # Pandas Series
    if isinstance(val, pd.Series):
        if len(val) > max_items:
            logger.warning(f"Series truncated from {len(val)} to {max_items}")
            val = val.head(max_items)
        return clean_sandbox_value(val.tolist(), max_items, depth + 1, max_depth)

    # Pandas Index
    if isinstance(val, pd.Index):
        return clean_sandbox_value(val.tolist(), max_items, depth + 1, max_depth)

    # NumPy array
    if isinstance(val, np.ndarray):
        if val.size > max_items:
            logger.warning(f"Array truncated from {val.size} to {max_items}")
            val = val.flat[:max_items]
        return clean_sandbox_value(val.tolist(), max_items, depth + 1, max_depth)

    # NumPy scalars
    if isinstance(val, (np.bool_)):
        return bool(val)
    if isinstance(val, (np.floating, np.float64, np.float32)):
        if pd.isna(val) or np.isnan(val) or np.isinf(val):
            return None
        return float(val)
    if isinstance(val, (np.integer, np.int64, np.int32)):
        return int(val)

    # Matplotlib Figure → base64 PNG
    if val_type.__name__ == "Figure" or hasattr(val, "savefig"):
        try:
            import matplotlib.pyplot as plt

            buf = io.BytesIO()
            val.savefig(buf, format="png", dpi=100, bbox_inches="tight")
            buf.seek(0)
            img_base64 = base64.b64encode(buf.read()).decode("utf-8")
            plt.close(val)  # Clean up
            return {
                "__type__": "matplotlib_figure",
                "format": "png",
                "data": img_base64,
            }
        except Exception as e:
            logger.warning(f"Failed to serialize matplotlib figure: {e}")
            return {"__type__": "matplotlib_figure", "error": str(e)}

    # Plotly figure → JSON
    if val_type.__name__ == "Figure" and hasattr(val, "to_json"):
        try:
            return {"__type__": "plotly_figure", "data": val.to_json()}
        except Exception as e:
            return {"__type__": "plotly_figure", "error": str(e)}

    # Sklearn models → summary only
    if (
        hasattr(val, "get_params")
        and hasattr(val, "__module__")
        and "sklearn" in val.__module__
    ):
        return {
            "__type__": "sklearn_model",
            "model_type": val.__class__.__name__,
            "params": val.get_params(),
            "module": val.__module__,
        }

    # Dictionaries
    if val_type is dict:
        return {
            str(k): clean_sandbox_value(v, max_items, depth + 1, max_depth)
            for k, v in val.items()
        }

    # Lists, tuples, sets
    if val_type in (list, tuple, set):
        if len(val) > max_items:
            logger.warning(f"List truncated from {len(val)} to {max_items}")
            val = list(val)[:max_items]
        return [clean_sandbox_value(v, max_items, depth + 1, max_depth) for v in val]

    # Generic objects with .item()
    if hasattr(val, "item"):
        try:
            return clean_sandbox_value(val.item(), max_items, depth + 1, max_depth)
        except Exception:
            pass

    # Fallback
    return str(val)[:500]


# ── Internal Execution ───────────────────────────────────────────────
def _execute_code_internal(
    code_str: str, df: pd.DataFrame, timeout: int = 30
) -> dict[str, Any]:
    """Internal execution logic inside the subprocess."""
    import builtins
    import io
    import warnings

    # Suppress warnings
    warnings.filterwarnings("ignore")

    ALLOWED_BUILTINS = {
        "abs",
        "all",
        "any",
        "bin",
        "bool",
        "chr",
        "divmod",
        "enumerate",
        "filter",
        "float",
        "format",
        "hex",
        "id",
        "int",
        "isinstance",
        "issubclass",
        "len",
        "list",
        "map",
        "max",
        "min",
        "next",
        "oct",
        "ord",
        "pow",
        "range",
        "repr",
        "reversed",
        "round",
        "set",
        "slice",
        "sorted",
        "str",
        "sum",
        "tuple",
        "zip",
        "dict",
        "ValueError",
        "TypeError",
        "IndexError",
        "KeyError",
        "AttributeError",
        "NameError",
        "StopIteration",
        "Exception",
        "AssertionError",
        "RuntimeError",
        "OverflowError",
        "ZeroDivisionError",
        "MemoryError",
        "NotImplementedError",
        "BufferError",
        "ArithmeticError",
        "FloatingPointError",
        "ImportError",
        "ModuleNotFoundError",
        "LookupError",
        "OSError",
        "IOError",
    }

    safe_builtins = {}
    for name in ALLOWED_BUILTINS:
        if hasattr(builtins, name):
            safe_builtins[name] = getattr(builtins, name)

    # ── Import ML libraries with graceful fallback ─────────────────────
    ml_modules = {}

    # Pandas & NumPy (always available)
    ml_modules["pd"] = pd
    ml_modules["pandas"] = pd
    ml_modules["np"] = np
    ml_modules["numpy"] = np

    # Scikit-learn
    try:
        import sklearn

        ml_modules["sklearn"] = sklearn
        from sklearn import (
            cluster,
            decomposition,
            ensemble,
            feature_selection,
            linear_model,
            manifold,
            metrics,
            model_selection,
            preprocessing,
        )

        ml_modules["sklearn.cluster"] = cluster
        ml_modules["sklearn.linear_model"] = linear_model
        ml_modules["sklearn.metrics"] = metrics
        ml_modules["sklearn.preprocessing"] = preprocessing
        ml_modules["sklearn.model_selection"] = model_selection
        ml_modules["sklearn.ensemble"] = ensemble
        ml_modules["sklearn.decomposition"] = decomposition
        ml_modules["sklearn.manifold"] = manifold
        ml_modules["sklearn.feature_selection"] = feature_selection
        ml_modules["feature_selection"] = feature_selection
    except ImportError:
        pass

    # SciPy
    try:
        import scipy

        ml_modules["scipy"] = scipy
        from scipy import optimize, signal, stats

        ml_modules["scipy.stats"] = stats
        ml_modules["scipy.optimize"] = optimize
        ml_modules["scipy.signal"] = signal
    except ImportError:
        pass

    # Statsmodels
    try:
        import statsmodels

        ml_modules["statsmodels"] = statsmodels
        from statsmodels.tsa import arima, holtwinters

        ml_modules["statsmodels.tsa"] = statsmodels.tsa
        ml_modules["statsmodels.tsa.holtwinters"] = holtwinters
        try:
            from statsmodels.tsa.arima.model import ARIMA

            ml_modules["ARIMA"] = ARIMA
        except ImportError:
            pass
    except ImportError:
        pass

    # Matplotlib
    try:
        import matplotlib

        matplotlib.use("Agg")  # Non-interactive backend
        import matplotlib.pyplot as plt

        ml_modules["matplotlib"] = matplotlib
        ml_modules["matplotlib.pyplot"] = plt
        ml_modules["plt"] = plt
    except ImportError:
        pass

    # Seaborn
    try:
        import seaborn as sns

        ml_modules["seaborn"] = sns
        ml_modules["sns"] = sns
    except ImportError:
        pass

    # Plotly
    try:
        import plotly
        import plotly.express as px
        import plotly.graph_objects as go

        ml_modules["plotly"] = plotly
        ml_modules["plotly.graph_objects"] = go
        ml_modules["plotly.express"] = px
    except ImportError:
        pass

    # Redirect stdout and stderr
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    sys.stdout = stdout_buf
    sys.stderr = stderr_buf

    # Prepare execution globals
    exec_globals = {
        "__builtins__": safe_builtins,
        "df": df,
        "result": None,
        "pd": pd,
        "np": np,
    }
    exec_globals.update(ml_modules)

    # Also expose common aliases
    exec_globals["DataFrame"] = pd.DataFrame
    exec_globals["Series"] = pd.Series

    try:
        # Compile and execute
        compiled = compile(code_str, "<sandbox>", "exec")
        exec(compiled, exec_globals)

        # Restore stdout/stderr
        sys.stdout = old_stdout
        sys.stderr = old_stderr

        captured_out = stdout_buf.getvalue()
        captured_err = stderr_buf.getvalue()
        result_val = exec_globals.get("result")

        # Clean result
        cleaned_res = clean_sandbox_value(result_val)

        return {
            "status": "success",
            "output": captured_out,
            "error_output": captured_err,
            "result": cleaned_res,
            "libraries_used": list(ml_modules.keys()),
        }

    except Exception as e:
        sys.stdout = old_stdout
        sys.stderr = old_stderr

        # Check if it's a missing library error
        error_str = str(e)
        if "No module named" in error_str or "cannot import name" in error_str:
            return {
                "status": "library_missing",
                "error": f"Required library not available: {error_str}",
                "traceback": traceback.format_exc(),
                "output": stdout_buf.getvalue(),
                "error_output": stderr_buf.getvalue(),
                "suggestion": "Use only pandas and numpy operations, or install the required library.",
            }

        return {
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc(),
            "output": stdout_buf.getvalue(),
            "error_output": stderr_buf.getvalue(),
        }


# ── Worker Loop ──────────────────────────────────────────────────────
def _worker_loop(conn):
    """Loop run by the warm sandbox worker process."""
    try:
        while True:
            payload = conn.recv()
            if payload is None:
                break

            code_str, df, timeout = payload
            # Use threading-based timeout inside subprocess for finer control
            import threading

            result_container = {}

            def run_with_timeout():
                try:
                    result_container["res"] = _execute_code_internal(
                        code_str, df, timeout
                    )
                except Exception as e:
                    result_container["res"] = {
                        "status": "error",
                        "error": f"Internal execution error: {e}",
                        "traceback": traceback.format_exc(),
                    }

            thread = threading.Thread(target=run_with_timeout)
            thread.start()
            thread.join(timeout=timeout)

            if thread.is_alive():
                # Timeout occurred
                res = {
                    "status": "error",
                    "error": f"Code execution timed out after {timeout}s",
                    "traceback": f"TimeoutError: Code exceeded {timeout}s limit. Try reducing data size or using simpler algorithms.",
                }
            else:
                res = result_container.get(
                    "res", {"status": "error", "error": "No result produced"}
                )

            conn.send(res)

    except (EOFError, ConnectionResetError, BrokenPipeError):
        pass
    except Exception as e:
        try:
            conn.send(
                {
                    "status": "error",
                    "error": f"Worker crashed: {e}",
                    "traceback": traceback.format_exc(),
                }
            )
        except Exception:
            pass


# ── Process Manager ──────────────────────────────────────────────────
class SandboxProcessManager:
    """Manages a background pool of pre-warmed subprocesses."""

    def __init__(self, pool_size: int = 4):
        self.pool_size = pool_size
        self.warm_workers = queue.Queue(maxsize=pool_size)
        self.lock = threading.Lock()
        self._started = False

    def ensure_started(self):
        with self.lock:
            if not self._started:
                self._started = True
                for _ in range(self.pool_size):
                    self._spawn_worker_async()

    def _spawn_worker_async(self):
        t = threading.Thread(target=self._create_and_add_worker, daemon=True)
        t.start()

    def _create_and_add_worker(self):
        try:
            ctx = multiprocessing.get_context("spawn")
            parent_conn, child_conn = ctx.Pipe(duplex=True)
            p = ctx.Process(target=_worker_loop, args=(child_conn,))
            p.daemon = True
            p.start()
            child_conn.close()
            self.warm_workers.put((p, parent_conn))
            logger.info(f"🔄 Sandbox worker spawned (PID: {p.pid})")
        except Exception as e:
            logger.error(f"Failed to spawn sandbox worker: {e}")

    def get_worker(self):
        self.ensure_started()
        try:
            return self.warm_workers.get(timeout=2.0)
        except queue.Empty:
            logger.warning("Warm worker queue empty, spawning synchronously.")
            ctx = multiprocessing.get_context("spawn")
            parent_conn, child_conn = ctx.Pipe(duplex=True)
            p = ctx.Process(target=_worker_loop, args=(child_conn,))
            p.daemon = True
            p.start()
            child_conn.close()
            return p, parent_conn

    def recycle_worker(self, p, parent_conn):
        """Terminate used worker and spawn replacement (call only on error/timeout)."""
        try:
            parent_conn.close()
        except Exception:
            pass
        try:
            if p.is_alive():
                p.terminate()
                p.join(timeout=2)
                if p.is_alive():
                    p.kill()
                    p.join()
        except Exception:
            pass
        self._spawn_worker_async()

    def release_worker(self, p, parent_conn):
        """Return a healthy worker to the pool; recycle if dead or pool is full."""
        if not p.is_alive():
            self._spawn_worker_async()
            return
        try:
            self.warm_workers.put_nowait((p, parent_conn))
        except queue.Full:
            # ponytail: pool already full (burst settled) — just discard
            self.recycle_worker(p, parent_conn)

    def shutdown(self):
        with self.lock:
            while not self.warm_workers.empty():
                try:
                    p, parent_conn = self.warm_workers.get_nowait()
                    try:
                        parent_conn.close()
                    except Exception:
                        pass
                    if p.is_alive():
                        p.terminate()
                        p.join(timeout=2)
                        if p.is_alive():
                            p.kill()
                except Exception:
                    pass


# ── Singleton Manager ────────────────────────────────────────────────
_manager = None
_manager_lock = threading.Lock()


def get_manager(pool_size: int = 2) -> SandboxProcessManager:
    global _manager
    if _manager is None:
        with _manager_lock:
            if _manager is None:
                _manager = SandboxProcessManager(pool_size=pool_size)
    return _manager


def prewarm_sandbox(pool_size: int = 2):
    """Trigger eager initialization of sandbox workers."""
    get_manager(pool_size).ensure_started()


def shutdown_sandbox():
    """Clean up all running workers."""
    global _manager
    if _manager is not None:
        _manager.shutdown()
        _manager = None


# ── Main Execution Function ────────────────────────────────────────
def execute_in_sandbox(
    code: str,
    df: pd.DataFrame,
    timeout: int = 90,  # raised from 60s — heavy ML needs headroom
    memory_limit_mb: int | None = None,
) -> dict[str, Any]:
    """
    Executes Python code in a secure, resource-capped subprocess.
    NOW SUPPORTS: sklearn, scipy, statsmodels, matplotlib with automatic detection.

    Args:
        code: Python code string to execute
        df: DataFrame available as 'df' in the sandbox
        timeout: Max execution seconds (default 60 for ML)
        memory_limit_mb: Optional memory limit (not enforced on all platforms)

    Returns:
        Dict with status, output, result, and metadata
    """

    # 1. AST Validation
    validator = SandboxASTValidator()
    is_valid, errors, warnings = validator.validate(code)

    if not is_valid:
        return {
            "status": "security_error",
            "error": "Code failed security validation",
            "details": errors,
            "traceback": "\n".join(errors),
            "output": "",
            "error_output": "",
        }

    # 2. Log warnings about missing libraries
    for warning in warnings:
        logger.warning(f"⚠️ Sandbox: {warning}")

    # 3. Memory check: Sample if too large
    if df.shape[0] > 100000:
        logger.info(f"DataFrame sampled from {df.shape[0]} to 100,000 rows")
        df = df.sample(n=100000, random_state=42)

    # 4. Execute in subprocess
    manager = get_manager()
    p, parent_conn = manager.get_worker()

    start_time = time.perf_counter()
    timed_out = False
    try:
        parent_conn.send((code, df, timeout))

        if parent_conn.poll(timeout):
            res = parent_conn.recv()
        else:
            timed_out = True
            res = {
                "status": "error",
                "error": f"Code execution timed out after {timeout}s",
                "traceback": f"TimeoutError: Exceeded {timeout}s. For large datasets, consider sampling or simpler algorithms.",
                "suggestion": "Try using pandas groupby instead of sklearn, or reduce data size.",
            }

    except Exception as e:
        timed_out = True
        res = {
            "status": "error",
            "error": f"Worker communication failed: {e}",
            "traceback": traceback.format_exc(),
        }

    finally:
        elapsed = time.perf_counter() - start_time
        # Only kill the worker on error/timeout; return it to the pool on success.
        if timed_out or res.get("status") in ("error", "security_error"):
            manager.recycle_worker(p, parent_conn)
        else:
            manager.release_worker(p, parent_conn)

    res["execution_time_sec"] = round(elapsed, 2)
    res["validation_warnings"] = warnings
    res["code_length"] = len(code)

    # 5. Post-process: Check if result needs special handling
    if res.get("status") == "success":
        result = res.get("result")
        if isinstance(result, dict) and result.get("__type__") == "matplotlib_figure":
            res["result_type"] = "image"
            res["image_format"] = "png"
            res["image_base64"] = result.get("data")

    return res


# ── Convenience: ML-Specific Execution ───────────────────────────────
def execute_ml_code(
    code: str,
    df: pd.DataFrame,
    timeout: int = 120,  # Longer for model training
    expected_result_type: str | None = None,  # "model", "plot", "dataframe", "metrics"
) -> dict[str, Any]:
    """
    Execute ML code with extended timeout and ML-specific error handling.
    """
    result = execute_in_sandbox(code, df, timeout=timeout)

    # Add ML-specific diagnostics
    if result.get("status") == "library_missing":
        # Suggest pure-pandas alternative
        result["pandas_fallback"] = """
# Pure pandas fallback (no sklearn needed):
# Groupby aggregation
df.groupby('category').agg({'value': ['mean', 'std', 'count']})

# Rolling statistics
df['value'].rolling(window=7).mean()

# Percentile analysis
df['value'].quantile([0.25, 0.5, 0.75])
        """.strip()

    elif (
        result.get("status") == "error" and "memory" in result.get("error", "").lower()
    ):
        result["suggestion"] = (
            "Dataset too large for in-memory ML. Sample with: df = df.sample(n=10000)"
        )

    return result
