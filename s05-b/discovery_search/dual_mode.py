"""S05-B2 dual-mode access: DIRECT + LOGIN_TAKEOVER.

DIRECT: official public API (GitHub/HF/Zenodo/OpenAlex) or lawful
public search-index records.  No login, no cookies.
LOGIN_TAKEOVER: for platforms whose in-app search is login-gated
(Douyin/Kuaishou/Bilibili/Xiaohongshu/WeChat Channels...).  The USER
logs in themselves in the live browser; the system only creates a
handoff ticket and, after the user confirms login, searches within
that visible session recording public links/metadata only.
Hard rules enforced here: never collect/store password, cookie,
token or verification code; never solve/bypass captcha, paywall or
access control (pause and hand back to user); never download,
extract audio, transcribe or train; candidates stay gate A.
This module is the state machine + handoff contract; the runnable
browser adapter, page-state detection and persistent ticket/task
binding live in browser_handoff.py + tasks.py (S05-B2.1).  The actual
in-session browsing is performed by the parent agent's live-browser
task; a user replying "已登录" alone never confirms login -- page
evidence (detect_page_state == logged_in_accessible) is required.
"""
import hashlib, time, uuid
from .connectors import CHANNEL_ACCESS

DIRECT, LOGIN_TAKEOVER = "direct", "login_takeover"
TAKEOVER_STATES = ("awaiting_user_login", "user_logged_in",
                   "searching_in_session", "paused_captcha",
                   "paused_rate_limit", "paused_user_action",
                   "paused_login_expired", "completed", "failed",
                   "expired", "cancelled")
FORBIDDEN_FIELDS = ("password", "cookie", "cookies", "token",
                    "access_token", "verification_code", "otp", "session_key")

# Which modes each channel supports (2026-12-14 assessment).
CHANNEL_MODES = {
 "douyin": [DIRECT, LOGIN_TAKEOVER],
 "kuaishou": [DIRECT, LOGIN_TAKEOVER],
 "bilibili": [DIRECT, LOGIN_TAKEOVER],
 "wechat_channels": [LOGIN_TAKEOVER],
 "xiaohongshu": [DIRECT, LOGIN_TAKEOVER],
 "baidu_tieba": [DIRECT, LOGIN_TAKEOVER],
 "local_forums_sites": [DIRECT],
 "podcast_platforms": [DIRECT],
 "local_broadcast_tv": [DIRECT],
 "universities_research": [DIRECT],
 "government_culture": [DIRECT],
 "github": [DIRECT],
 "x_twitter": [LOGIN_TAKEOVER],
 "reddit": [DIRECT, LOGIN_TAKEOVER],
 "search_engines": [DIRECT],
 "huggingface_datasets": [DIRECT],
 "kaggle_datasets": [DIRECT, LOGIN_TAKEOVER],
 "zenodo": [DIRECT],
 "openslr": [DIRECT],
}

def supported_modes(channel_id):
    if channel_id not in CHANNEL_ACCESS:
        raise ValueError(f"unknown_channel:{channel_id}")
    return list(CHANNEL_MODES.get(channel_id, [DIRECT]))

def choose_mode(channel_id, preferred=None):
    modes = supported_modes(channel_id)
    if preferred:
        if preferred not in modes:
            raise ValueError(f"mode_not_supported:{channel_id}:{preferred}")
        return preferred
    # Direct first; takeover only when direct cannot search in-app.
    return DIRECT if DIRECT in modes else LOGIN_TAKEOVER

def _reject_secrets(payload):
    """Recursively reject credential-shaped fields at any depth."""
    if isinstance(payload, dict):
        for k, v in payload.items():
            if str(k).lower() in FORBIDDEN_FIELDS:
                raise ValueError(f"forbidden_credential_field:{k}")
            _reject_secrets(v)
    elif isinstance(payload, (list, tuple)):
        for v in payload:
            _reject_secrets(v)

class TakeoverTicket:
    """One login-takeover handoff. Holds no credentials, ever."""
    def __init__(self, channel_id, queries, ttl_seconds=1800):
        if LOGIN_TAKEOVER not in supported_modes(channel_id):
            raise ValueError(f"takeover_not_supported:{channel_id}")
        self.ticket_id = "takeover-" + uuid.uuid4().hex[:16]
        self.channel_id = channel_id
        self.queries = list(queries)
        self.state = "awaiting_user_login"
        self.created_at = time.time()
        self.expires_at = self.created_at + ttl_seconds
        self.history = [(self.state, self.created_at)]
        self.results = []
        self.pause_reason = None
        self.verification = None

    def _set(self, state):
        if state not in TAKEOVER_STATES:
            raise ValueError(f"invalid_takeover_state:{state}")
        if time.time() > self.expires_at and state not in ("expired", "cancelled"):
            self.state = "expired"; self.history.append(("expired", time.time()))
            raise ValueError("takeover_ticket_expired_relogin_required")
        self.state = state; self.history.append((state, time.time()))

    def user_instructions(self):
        return {
            "ticket_id": self.ticket_id, "channel_id": self.channel_id,
            "state": self.state,
            "instruction": ("请您本人在浏览器里打开该平台并亲自登录（扫码/短信均由您操作），"
                            "不要把密码、验证码、Cookie 发给任何人；仅回复“已登录”不够，"
                            "系统会通过浏览器页面状态验证确已登录且搜索页可访问后，"
                            "才在可见页面内搜索并登记公开链接，不下载、不提取音频。"),
            "queries": self.queries,
            "stop_conditions": ["出现验证码/风控立即暂停交还您处理",
                                "出现付费墙立即停止该条",
                                "限流立即暂停，不高频重试"],
        }

    def confirm_user_logged_in(self, payload=None, snapshot=None,
                               detection=None):
        """Confirm login ONLY from page evidence: either a browser
        snapshot (detected here) or a detection dict produced by
        browser_handoff.detect_page_state.  Bare user confirmation
        raises login_verification_required."""
        _reject_secrets(payload)
        if time.time() > self.expires_at:
            self.state = "expired"
            self.history.append(("expired", time.time()))
            raise ValueError("takeover_ticket_expired_relogin_required")
        if self.state != "awaiting_user_login":
            raise ValueError(f"cannot_confirm_login_from:{self.state}")
        if detection is None and snapshot is not None:
            from .browser_handoff import detect_page_state
            detection = detect_page_state(self.channel_id, snapshot)
        if not detection or detection.get("state") != \
                "logged_in_accessible":
            raise ValueError(
                "login_verification_required_page_evidence_not_user_"
                "reply")
        self.verification = detection
        self._set("user_logged_in"); return self.state

    def verify_login_with_snapshot(self, snapshot):
        return self.confirm_user_logged_in(snapshot=snapshot)

    def begin_search(self):
        if self.state not in ("user_logged_in", "paused_captcha",
                              "paused_rate_limit", "paused_user_action"):
            raise ValueError(f"cannot_begin_search_from:{self.state}")
        self._set("searching_in_session"); return self.state

    def pause(self, reason):
        mapping = {"captcha": "paused_captcha", "rate_limit": "paused_rate_limit",
                   "user_action": "paused_user_action",
                   "login_expired": "paused_login_expired"}
        if reason not in mapping:
            raise ValueError(f"invalid_pause_reason:{reason}")
        self.pause_reason = reason; self._set(mapping[reason])
        return self.state

    def complete(self, results, payload=None):
        _reject_secrets(payload)
        if self.state != "searching_in_session":
            raise ValueError(f"cannot_complete_from:{self.state}")
        for r in results:
            _reject_secrets(r)
            if not r.get("url"):
                raise ValueError("takeover_result_missing_url")
        self.results = list(results); self._set("completed")
        return {"ticket_id": self.ticket_id, "channel_id": self.channel_id,
                "state": self.state, "candidate_count": len(self.results),
                "gate": "A", "note": "public links/metadata only; "
                "unauthorized for download/extract/transcribe/train"}

    def cancel(self):
        self._set("cancelled"); return self.state
