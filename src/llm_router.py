from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Dict, List

from src.models import LLMReply, ModelProbeResult, RouteDecision


class LLMRouter:
    def __init__(self, config: Dict):
        self.config = config
        self.providers = config.get("providers", {})

    def choose_model(self, role: str, complexity_score: int, has_history_failures: bool, prefer_free: bool | None = None) -> str:
        ordered: List[str] = self.config.get("models", {}).get(role, [])
        if not ordered:
            raise ValueError(f"No model configured for role: {role}")

        hard_threshold = int(self.config.get("routing", {}).get("complexity_hard_threshold", 8))
        prefer_free = self.config.get("routing", {}).get("prefer_free_models", True) if prefer_free is None else prefer_free

        ranked: List[tuple[int, str]] = []
        for position, model_key in enumerate(ordered):
            provider_cfg = self.providers.get(model_key, {})
            score = position
            if not provider_cfg.get("enabled", True):
                score += 1000
            if prefer_free and not provider_cfg.get("free_tier", False):
                score += 10
            if complexity_score >= hard_threshold and int(provider_cfg.get("capability_score", 1)) < 4:
                score += 6
            if has_history_failures and int(provider_cfg.get("reliability_score", 1)) < 4:
                score += 4
            if not self.has_credentials(model_key):
                score += 100
            ranked.append((score, model_key))

        ranked.sort(key=lambda item: item[0])
        return ranked[0][1]

    def choose_route(self, complexity_score: int, has_history_failures: bool) -> RouteDecision:
        return RouteDecision(
            planner_key=self.choose_model("planner", complexity_score, has_history_failures),
            tester_key=self.choose_model("tester", complexity_score, has_history_failures),
            validator_key=self.choose_model("validator", complexity_score, has_history_failures),
            reporter_key=self.choose_model("reporter", complexity_score, has_history_failures),
            skill_key=self.choose_model("skill", complexity_score, has_history_failures),
            reason=self._route_reason(complexity_score, has_history_failures),
        )

    def has_credentials(self, model_key: str) -> bool:
        provider_cfg = self.providers.get(model_key, {})
        return bool(provider_cfg.get("enabled", True) and str(provider_cfg.get("api_key", "")).strip())

    def list_models(self) -> List[Dict]:
        details: List[Dict] = []
        referenced_by = self._roles_by_model()
        for model_key, provider_cfg in self.providers.items():
            details.append(
                {
                    "key": model_key,
                    "enabled": bool(provider_cfg.get("enabled", True)),
                    "provider": provider_cfg.get("provider", "unknown"),
                    "model": provider_cfg.get("model", model_key),
                    "free_tier": bool(provider_cfg.get("free_tier", False)),
                    "capability_score": int(provider_cfg.get("capability_score", 0)),
                    "reliability_score": int(provider_cfg.get("reliability_score", 0)),
                    "has_credentials": self.has_credentials(model_key),
                    "credential_source": provider_cfg.get("credential_source", ""),
                    "roles": referenced_by.get(model_key, []),
                }
            )
        return details

    def probe_model(self, model_key: str) -> ModelProbeResult:
        provider_cfg = self.providers.get(model_key, {})
        if not provider_cfg:
            return ModelProbeResult(key=model_key, ok=False, reachable=False, model=model_key, provider="unknown", reason="provider not configured")
        if not provider_cfg.get("enabled", True):
            return ModelProbeResult(
                key=model_key,
                ok=False,
                reachable=False,
                model=provider_cfg.get("model", model_key),
                provider=provider_cfg.get("provider", "unknown"),
                reason="provider disabled",
            )
        if not self.has_credentials(model_key):
            return ModelProbeResult(
                key=model_key,
                ok=False,
                reachable=False,
                model=provider_cfg.get("model", model_key),
                provider=provider_cfg.get("provider", "unknown"),
                reason="missing api key",
            )

        prompt = str(self.config.get("routing", {}).get("model_probe_prompt", "Reply exactly with OK."))
        reply = self.ask(model_key, "You are a healthcheck agent.", prompt)
        reachable = (not reply.fallback) or ("429" in reply.error) or ("RateLimitReached" in reply.error)
        return ModelProbeResult(
            key=model_key,
            ok=not reply.fallback and "ok" in reply.text.lower(),
            reachable=reachable,
            model=reply.model,
            provider=reply.provider,
            reason=(reply.error or reply.text)[:200],
        )

    def probe_all_models(self) -> List[ModelProbeResult]:
        return [self.probe_model(model_key) for model_key in self.providers]

    def ask(self, model_key: str, system_prompt: str, user_prompt: str) -> LLMReply:
        provider_cfg = self.providers.get(model_key, {})
        if not provider_cfg.get("enabled", True):
            return LLMReply(
                text=self._fallback_response(system_prompt, user_prompt),
                model=provider_cfg.get("model", "fallback"),
                provider=provider_cfg.get("provider", "fallback"),
                fallback=True,
            )
        api_key = provider_cfg.get("api_key", "")
        if not api_key:
            return LLMReply(
                text=self._fallback_response(system_prompt, user_prompt),
                model=provider_cfg.get("model", "fallback"),
                provider=provider_cfg.get("provider", "fallback"),
                fallback=True,
                error="missing api key",
            )

        try:
            message = self._chat_completion_http(provider_cfg, api_key, system_prompt, user_prompt)
            return LLMReply(
                text=message,
                model=provider_cfg.get("model", model_key),
                provider=provider_cfg.get("provider", "unknown"),
                fallback=False,
            )
        except Exception as exc:
            return LLMReply(
                text=self._fallback_response(system_prompt, user_prompt),
                model=provider_cfg.get("model", "fallback"),
                provider=provider_cfg.get("provider", "fallback"),
                fallback=True,
                error=str(exc),
            )

    @staticmethod
    def _chat_completion_http(provider_cfg: Dict, api_key: str, system_prompt: str, user_prompt: str) -> str:
        base_url = str(provider_cfg.get("base_url", "")).rstrip("/")
        if not base_url:
            raise ValueError("provider base_url is required")
        endpoint = f"{base_url}/chat/completions"

        payload = {
            "model": provider_cfg.get("model"),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": provider_cfg.get("temperature", 0),
            "stream": False,
        }
        payload[str(provider_cfg.get("max_tokens_param", "max_tokens"))] = provider_cfg.get("max_tokens", 4096)

        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"provider http error: {exc.code}, {detail[:200]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"provider network error: {exc.reason}") from exc

        data = json.loads(body)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("provider response has no choices")
        content = ((choices[0].get("message") or {}).get("content") or "").strip()
        if not content:
            raise RuntimeError("provider response content is empty")
        return content

    @staticmethod
    def _fallback_response(system_prompt: str, user_prompt: str) -> str:
        if "report" in system_prompt.lower() or "报告" in system_prompt:
            return "测试执行完成。报告由本地规则引擎生成，建议关注失败步骤并补充重试验证。"
        if "planner" in system_prompt.lower() or "规划" in system_prompt:
            return "执行策略: 先做环境检查，再按步骤执行功能测试，最后输出结构化报告与可复用 skill。"
        if "validator" in system_prompt.lower() or "校验" in system_prompt:
            return "校验结果: 当前失败更像是环境或断言不匹配，建议补充诊断命令并保留 stdout/stderr。"
        if "skill" in system_prompt.lower() or "技能" in system_prompt:
            return "建议生成一个包含环境采集和失败重试前置检查的 skill。"
        return f"本地回退模式响应: {user_prompt[:200]}"

    @staticmethod
    def _route_reason(complexity_score: int, has_history_failures: bool) -> str:
        reasons: List[str] = []
        reasons.append(f"complexity_score={complexity_score}")
        reasons.append(f"history_failures={has_history_failures}")
        if complexity_score >= 8:
            reasons.append("prefer higher capability models")
        else:
            reasons.append("prefer free/lightweight models")
        return ", ".join(reasons)

    def _roles_by_model(self) -> Dict[str, List[str]]:
        mapping: Dict[str, List[str]] = {}
        for role, ordered in self.config.get("models", {}).items():
            for model_key in ordered:
                mapping.setdefault(model_key, []).append(role)
        return mapping
