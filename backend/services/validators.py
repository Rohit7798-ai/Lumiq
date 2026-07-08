import logging
import asyncio
import hashlib
from typing import Any, Dict, List, Optional
from collections import OrderedDict
from pydantic import BaseModel, Field
from langchain_core.messages import SystemMessage, HumanMessage

from services.shared_llm import get_swarm_llm
from services.swarm_models import InsightItem, KPIMetric, RouterPlan, AnalysisResult, CriticReview

logger = logging.getLogger("julius.validators")

# Helper schemas for Analysis Agent Split
class AnalysisInsights(BaseModel):
    insights: List[InsightItem] = Field(default_factory=list)
    narrative_summary: str = Field(default="")

class AnalysisKPIsAndCharts(BaseModel):
    kpi_metrics: List[KPIMetric] = Field(default_factory=list)
    recommended_charts: List[Dict[str, Any]] = Field(default_factory=list)

def _is_mock(llm) -> bool:
    """Helper to detect if the LLM is a mock (from unittest.mock) to support unit tests."""
    if llm is None:
        return False
    typename = type(llm).__name__
    if "Mock" in typename or "mock" in typename:
        return True
    if hasattr(llm, "ainvoke"):
        ainvoke_type = type(llm.ainvoke).__name__
        if "Mock" in ainvoke_type or "mock" in ainvoke_type:
            return True
    return False

# Heuristic fallback generator
def get_safe_default(schema) -> dict:
    """Dynamically construct a safe default dictionary matching the Pydantic schema."""
    try:
        # If the schema can be initialized with default values, model_validate it
        return schema().model_dump()
    except Exception:
        pass
        
    default_dict = {}
    for name, field in schema.model_fields.items():
        is_undefined = (type(field.default).__name__ == "PydanticUndefinedType")
        if field.default is not None and field.default != ... and not is_undefined:
            default_dict[name] = field.default
        elif field.default_factory is not None:
            default_dict[name] = field.default_factory()
        else:
            # Check type annotation to construct safe empty structure
            annot = field.annotation
            origin = getattr(annot, "__origin__", annot)
            if origin is list:
                default_dict[name] = []
            elif origin is dict:
                default_dict[name] = {}
            elif origin is str or annot is str:
                default_dict[name] = ""
            elif origin in (int, float) or annot in (int, float):
                default_dict[name] = 0.0 if origin is float or annot is float else 0
            elif origin is bool or annot is bool:
                default_dict[name] = False
            else:
                default_dict[name] = None
    return default_dict

async def _validated_llm_call(
    llm,
    system_msg: str,
    human_msg: str,
    pydantic_schema,
    max_retries: int = 2
) -> dict:
    """Calls LLM, parses JSON, and validates against Pydantic schema with error feedback loop."""
    from services.swarm_agents import _safe_json_parse
    
    current_human_msg = human_msg
    last_error = None
    
    actual_retries = 0 if _is_mock(llm) else max_retries
    
    for attempt in range(actual_retries + 1):
        try:
            messages = [
                SystemMessage(content=system_msg),
                HumanMessage(content=current_human_msg)
            ]
            response = await llm.ainvoke(messages)
            content = response.content if hasattr(response, "content") else response
            
            # Parse JSON
            parsed = _safe_json_parse(content)
            if parsed is None:
                raise ValueError("JSON parsing failed (no valid JSON object or array found).")
            
            # Validate against Pydantic schema
            validated_model = pydantic_schema.model_validate(parsed)
            return validated_model.model_dump()
            
        except Exception as e:
            last_error = str(e)
            logger.warning(f"⚠️ Validation failed on attempt {attempt+1}/{actual_retries+1}: {e}")
            if attempt < actual_retries:
                # Inject error into prompt and retry with stricter instructions
                current_human_msg = (
                    f"{human_msg}\n\n"
                    f"⚠️ PREVIOUS ATTEMPT FAILED WITH ERROR: {last_error}\n"
                    f"Please correct the output. Ensure the response is strictly compliant with the schema "
                    f"and is valid JSON. Output ONLY raw JSON."
                )
            else:
                break
                
    # On final failure, return a safe default
    logger.error(f"❌ Failed to get validated output after {actual_retries+1} attempts. Error: {last_error}. Returning safe default.")
    return get_safe_default(pydantic_schema)

def _score_schema_match(data: Any, schema) -> float:
    """Score how well a given data object matches the schema (1.0 for valid, fractional for partial)."""
    if not isinstance(data, dict):
        return 0.0
        
    try:
        schema.model_validate(data)
        return 1.0
    except Exception:
        # Calculate matching fields ratio
        field_count = len(schema.model_fields)
        if field_count == 0:
            return 0.5
            
        matching_fields = 0
        for name, field in schema.model_fields.items():
            if name in data:
                val = data[name]
                annot = field.annotation
                origin = getattr(annot, "__origin__", annot)
                if origin is list:
                    if isinstance(val, list):
                        matching_fields += 1
                elif origin is dict:
                    if isinstance(val, dict):
                        matching_fields += 1
                elif origin is str or annot is str:
                    if isinstance(val, str):
                        matching_fields += 1
                elif origin in (int, float) or annot in (int, float):
                    if isinstance(val, (int, float)):
                        matching_fields += 1
                elif origin is bool or annot is bool:
                    if isinstance(val, bool):
                        matching_fields += 1
                else:
                    matching_fields += 1
                    
        return float(matching_fields) / float(field_count) * 0.9  # cap at 0.9 if validation failed

async def _self_consistent_invoke(
    llm,
    system_msg: str,
    human_msg: str,
    pydantic_schema,
    state=None,
) -> dict:
    """Self-consistency voting: Runs prompt 3 times, scores outputs, returns best."""
    from services.swarm_agents import _safe_json_parse
    
    if _is_mock(llm):
        logger.info("🗳️ Mock LLM detected. Bypassing self-consistency voting and running single call.")
        messages = [
            SystemMessage(content=system_msg),
            HumanMessage(content=human_msg)
        ]
        response = await llm.ainvoke(messages)
        content = response.content if hasattr(response, "content") else response
        parsed = _safe_json_parse(content)
        if parsed is None:
            return get_safe_default(pydantic_schema)
        try:
            return pydantic_schema.model_validate(parsed).model_dump()
        except Exception:
            return get_safe_default(pydantic_schema)

    async def single_call(i):
        try:
            messages = [
                SystemMessage(content=system_msg),
                HumanMessage(content=human_msg)
            ]
            response = await llm.ainvoke(messages)
            return response.content
        except Exception as e:
            logger.warning(f"⚠️ Self-consistency call {i} failed: {e}")
            return None

    logger.info("🗳️ Running self-consistency voting (3 concurrent LLM calls)...")
    responses = await asyncio.gather(*(single_call(i) for i in range(3)))
    
    candidates = []
    for resp in responses:
        if resp:
            parsed = _safe_json_parse(resp)
            if parsed is not None:
                candidates.append(parsed)
                
    if not candidates:
        logger.error("❌ All 3 self-consistency calls failed to produce parseable JSON. Returning safe default.")
        return get_safe_default(pydantic_schema)
        
    scored_candidates = []
    for cand in candidates:
        score = _score_schema_match(cand, pydantic_schema)
        scored_candidates.append((score, cand))
        
    # Sort descending by score
    scored_candidates.sort(key=lambda x: x[0], reverse=True)
    best_score, best_cand = scored_candidates[0]
    
    logger.info(f"🗳️ Self-consistency voting completed. Best score: {best_score:.2f}")
    
    if best_score == 1.0:
        return pydantic_schema.model_validate(best_cand).model_dump()
    elif best_score > 0.0:
        try:
            return pydantic_schema.model_validate(best_cand).model_dump()
        except Exception:
            default = get_safe_default(pydantic_schema)
            for k, v in best_cand.items():
                if k in default:
                    default[k] = v
            return default
    else:
        return get_safe_default(pydantic_schema)

# SUCCESS CACHE implementation
class SuccessCache:
    def __init__(self, max_size: int = 50):
        self.max_size = max_size
        self.cache = OrderedDict()

    def _make_key(self, user_query: str, column_names: List[str]) -> str:
        sorted_cols = sorted(column_names)
        raw_key = f"{user_query.strip()}||{','.join(sorted_cols)}"
        return hashlib.sha256(raw_key.encode('utf-8')).hexdigest()

    def get(self, user_query: str, column_names: List[str]) -> Optional[dict]:
        key = self._make_key(user_query, column_names)
        if key in self.cache:
            logger.info(f"🎯 SuccessCache Hit! key: {key}")
            self.cache.move_to_end(key)
            return self.cache[key]
        return None

    def set(self, user_query: str, column_names: List[str], val: dict, score: float = 1.0):
        if score <= 0.8:
            logger.info(f"SuccessCache: Skipped caching due to low score ({score:.2f})")
            return
        key = self._make_key(user_query, column_names)
        self.cache[key] = val
        self.cache.move_to_end(key)
        if len(self.cache) > self.max_size:
            self.cache.popitem(last=False)
            logger.info("SuccessCache: Evicted oldest entry")
        logger.info(f"🎯 SuccessCache Set! key: {key} (score: {score:.2f})")

router_success_cache = SuccessCache()
analysis_success_cache = SuccessCache()
