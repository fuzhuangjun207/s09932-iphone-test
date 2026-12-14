"""S05-B2.1 runnable browser login-takeover adapter layer.

What this module IS: platform entry/search URL templates, page-state
detection from a browser snapshot (URL + visible text + anchors),
search-result DOM/link extraction into gate-A candidate metadata, a
Playwright-over-CDP session adapter (attach to a browser the USER
started and logged into themselves), a generic callable adapter for
the parent agent's live-browser task, and a service binding
takeover tickets to the persistent task queue + candidate store.

What it is NOT: proof that a real Douyin/Kuaishou/Bilibili login or
in-session search happened.  A generic subagent cannot operate the
live browser, so real platform verification stays BLOCKED until the
parent agent runs a live-browser task and the user logs in
personally.  Fixture snapshots are labelled source="fixture" and are
rejected by production ingest; only source="live_browser" snapshots
returned by a real browser session may create production records.
A user replying "已登录" is never sufficient: login is accepted only
when detect_page_state() sees a logged-in, accessible page.

Hard rules: never request/collect/store password, SMS code, cookie,
token or session storage (the CDP adapter never reads cookies or
web storage state); captcha/risk-control, rate-limit and paywall pause
and hand back to the user; candidates are public links/metadata at
gate A only -- no download, audio extraction, transcription, train.
"""
import html as _html
import json
import re
import time
import urllib.parse
import uuid
from html.parser import HTMLParser

from .dual_mode import LOGIN_TAKEOVER, _reject_secrets

KEYWORDS = ["江西方言", "南昌话", "赣语"]

PLATFORMS = {
    "douyin": {
        "name": "抖音",
        "domains": ("douyin.com",),
        "entry_url": "https://www.douyin.com/",
        "search_url_template": "https://www.douyin.com/search/{query}",
        "content_patterns": (r"^/video/\d+/?$", r"^/note/\d+/?$"),
    },
    "kuaishou": {
        "name": "快手",
        "domains": ("kuaishou.com",),
        "entry_url": "https://www.kuaishou.com/",
        "search_url_template":
            "https://www.kuaishou.com/search/video?searchKey={query}",
        "content_patterns": (r"^/short-video/[\w-]+/?$",
                             r"^/video/[\w-]+/?$"),
    },
    "bilibili": {
        "name": "B站",
        "domains": ("bilibili.com",),
        "entry_url": "https://www.bilibili.com/",
        "search_url_template":
            "https://search.bilibili.com/all?keyword={query}",
        "content_patterns": (r"^/video/(BV[\w]+|av\d+)/?$",),
    },
}

CAPTCHA_MARKERS = ("验证码", "安全验证", "滑动验证", "人机验证",
                   "请完成验证", "拖动滑块", "captcha",
                   "verify you are human")
RATE_LIMIT_MARKERS = ("访问频繁", "请求过于频繁", "操作频繁",
                      "频率过高", "rate limit", "too many requests")
PAYWALL_MARKERS = ("付费观看", "开通会员观看", "购买后观看", "paywall")
LOGIN_EXPIRED_MARKERS = ("登录已过期", "登录状态已失效", "登录失效",
                         "请重新登录", "session expired")
LOGIN_REQUIRED_MARKERS = ("扫码登录", "手机号登录", "请先登录",
                          "登录后查看", "登录后搜索", "立即登录",
                          "账号登录", "密码登录")
LOGGED_IN_STRONG = ("退出登录", "个人中心", "我的主页", "我的收藏",
                    "创作中心", "发布作品", "投稿", "消息中心")
LOGGED_IN_WEAK = ("消息", "收藏", "历史记录", "关注", "粉丝")
SEARCH_MARKERS = ("搜索结果", "综合排序", "相关搜索")
JIANGXI_CITIES = ("南昌", "景德镇", "萍乡", "九江", "新余", "鹰潭",
                  "赣州", "吉安", "宜春", "抚州", "上饶", "泰和",
                  "丰城", "樟树", "高安", "乐平", "瑞金", "井冈山")


class BrowserAdapterUnavailable(Exception):
    """Raised when no real browser automation backend is available.
    Callers must record BLOCKED, never fabricate a session."""


def search_url(channel_id, query):
    p = PLATFORMS[channel_id]
    return p["search_url_template"].format(
        query=urllib.parse.quote(query))


class _AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors, self.text_parts = [], []
        self._cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self._cur = {"href": a["href"],
                         "title": a.get("title") or a.get("aria-label")
                         or "", "text": ""}

    def handle_data(self, data):
        t = data.strip()
        if t:
            self.text_parts.append(t)
            if self._cur is not None:
                self._cur["text"] = (self._cur["text"] + " " + t).strip()

    def handle_endtag(self, tag):
        if tag == "a" and self._cur is not None:
            self.anchors.append(self._cur)
            self._cur = None


def parse_snapshot(snapshot):
    """Normalize {url,title,html|visible_text,links,source,...}.

    Rejects any credential-shaped field anywhere in the payload."""
    if not isinstance(snapshot, dict):
        raise ValueError("snapshot_must_be_object")
    _reject_secrets(snapshot)
    url = snapshot.get("url") or ""
    if not url.startswith(("https://", "http://")):
        raise ValueError("snapshot_missing_url")
    links = [dict(l) for l in (snapshot.get("links") or [])]
    for l in links:
        _reject_secrets(l)
    text = snapshot.get("visible_text") or snapshot.get("text") or ""
    if snapshot.get("html"):
        parser = _AnchorParser()
        parser.feed(snapshot["html"])
        links.extend(parser.anchors)
        text = (text + "\n" + "\n".join(parser.text_parts)).strip()
    return {"url": url, "title": snapshot.get("title") or "",
            "visible_text": text, "links": links,
            "source": snapshot.get("source") or "unknown",
            "captured_at": snapshot.get("captured_at")}


def _host_ok(channel_id, url):
    host = urllib.parse.urlparse(url).hostname or ""
    return any(host == d or host.endswith("." + d)
               for d in PLATFORMS[channel_id]["domains"])


def _hits(text_low, markers):
    return [m for m in markers if m.lower() in text_low]


def detect_page_state(channel_id, snapshot):
    """Fail-closed page-state detection.  Returns state + markers.

    logged_in_accessible requires the platform host, no captcha /
    rate-limit / paywall / login-expired wall, and either >=2 strong
    logged-in markers or 1 strong + (weak marker or visible search
    results).  Anything ambiguous is login_required or unknown --
    never assumed logged in."""
    if channel_id not in PLATFORMS:
        raise ValueError(f"unknown_browser_platform:{channel_id}")
    snap = parse_snapshot(snapshot)
    text = (snap["title"] + "\n" + snap["visible_text"] + "\n" +
            "\n".join((l.get("text") or "") for l in snap["links"]))
    low = text.lower()
    host_ok = _host_ok(channel_id, snap["url"])
    found = {
        "captcha": _hits(low, CAPTCHA_MARKERS),
        "rate_limit": _hits(low, RATE_LIMIT_MARKERS),
        "paywall": _hits(low, PAYWALL_MARKERS),
        "login_expired": _hits(low, LOGIN_EXPIRED_MARKERS),
        "login_required": _hits(low, LOGIN_REQUIRED_MARKERS),
        "logged_in_strong": _hits(low, LOGGED_IN_STRONG),
        "logged_in_weak": _hits(low, LOGGED_IN_WEAK),
        "search": _hits(low, SEARCH_MARKERS),
    }
    content_links = _content_links(channel_id, snap)
    base = {"channel_id": channel_id, "url": snap["url"],
            "host_ok": host_ok, "markers": found,
            "content_link_count": len(content_links),
            "source": snap["source"],
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                         time.gmtime())}
    if not host_ok:
        return {**base, "state": "unknown",
                "reason": "url_host_not_platform_domain"}
    for state, key in (("captcha_or_risk", "captcha"),
                       ("rate_limited", "rate_limit"),
                       ("paywall", "paywall"),
                       ("login_expired", "login_expired")):
        if found[key]:
            return {**base, "state": state,
                    "reason": f"{key}_marker_present"}
    strong = len(found["logged_in_strong"])
    corroborated = bool(found["logged_in_weak"] or found["search"]
                        or content_links)
    if strong >= 2 or (strong >= 1 and corroborated):
        return {**base, "state": "logged_in_accessible",
                "reason": "logged_in_markers_corroborated",
                "login_prompt_also_present":
                    bool(found["login_required"])}
    if found["login_required"]:
        return {**base, "state": "login_required",
                "reason": "login_wall_without_logged_in_evidence"}
    return {**base, "state": "unknown",
            "reason": "insufficient_logged_in_evidence_fail_closed"}


def _canonical_url(channel_id, href, base_url):
    url = urllib.parse.urljoin(base_url, _html.unescape(href or ""))
    parts = urllib.parse.urlparse(url)
    if parts.scheme not in ("https", "http"):
        return None
    if not _host_ok(channel_id, url):
        return None
    if not any(re.match(p, parts.path)
               for p in PLATFORMS[channel_id]["content_patterns"]):
        return None
    # Strip tracking query/fragment: identity is the content path.
    return urllib.parse.urlunparse(
        (parts.scheme, parts.netloc, parts.path.rstrip("/") or "/",
         "", "", ""))


def _content_links(channel_id, snap):
    out, seen = [], set()
    for link in snap["links"]:
        url = _canonical_url(channel_id, link.get("href")
                             or link.get("url") or "", snap["url"])
        if not url or url in seen:
            continue
        seen.add(url)
        title = (link.get("text") or link.get("title") or "").strip()
        out.append({"url": url, "title": title or "unknown",
                    "creator_name": link.get("creator_name")
                    or "unknown",
                    "published_at": link.get("published_at")
                    or "unknown"})
    return out


def _region_clues(title, query):
    city = next((c for c in JIANGXI_CITIES if c in title), None)
    province = "江西" if (city or "江西" in title or "赣" in title) \
        else "unknown"
    if "南昌话" in title or "南昌方言" in title:
        point = "南昌话(候选)"
    elif city and ("话" in title or "方言" in title):
        point = f"{city}话/方言(候选)"
    elif "赣语" in title or "江西方言" in title:
        point = "江西方言/赣语(候选,具体点未知)"
    else:
        point = "unknown"
    return province, (city or "unknown"), point


def extract_search_results(channel_id, snapshot, query):
    """Extract deduped gate-A candidates from a search-page snapshot.
    Only platform content URLs; search/profile/login links excluded.
    Region/dialect are title clues only, speaker unverified."""
    snap = parse_snapshot(snapshot)
    out = []
    for link in _content_links(channel_id, snap):
        province, city, point = _region_clues(link["title"], query)
        out.append({
            "channel_id": channel_id, "url": link["url"],
            "title": link["title"],
            "creator_name": link["creator_name"],
            "published_at": link["published_at"],
            "content_type": "video",
            "candidate_province": province, "candidate_city": city,
            "candidate_county": "unknown",
            "candidate_township": "unknown",
            "candidate_dialect_point": point,
            "region_basis": "browser search-result title only; "
                            "speaker/origin unverified",
            "region_confidence": "candidate_only",
            "search_keyword": query,
            "gate": "A",
        })
    return out


# ------------------------------------------------------------------
# Session adapters.  None of them read cookies or web storage.
# ------------------------------------------------------------------
class GenericBrowserAdapter:
    """Wrap parent live-browser callables: goto(url), snapshot()->dict.
    The parent task performs real navigation/login handoff; this
    adapter only drives the documented interface."""
    def __init__(self, goto_fn, snapshot_fn, source="live_browser"):
        self._goto, self._snapshot, self.source = \
            goto_fn, snapshot_fn, source

    def goto(self, url):
        return self._goto(url)

    def snapshot(self):
        snap = dict(self._snapshot())
        snap.setdefault("source", self.source)
        return snap

    def open_entry(self, channel_id):
        self.goto(PLATFORMS[channel_id]["entry_url"])
        return self.snapshot()

    def open_search(self, channel_id, query):
        self.goto(search_url(channel_id, query))
        return self.snapshot()


class FixtureBrowserAdapter(GenericBrowserAdapter):
    """Local HTML fixtures for parser/state tests ONLY.  Snapshots
    are source='fixture' and production ingest rejects them."""
    def __init__(self, pages_by_url):
        self.pages, self.current = dict(pages_by_url), None
        super().__init__(self._goto, self._snap, source="fixture")

    def _goto(self, url):
        if url not in self.pages:
            raise BrowserAdapterUnavailable(
                f"fixture_page_missing:{url}")
        self.current = url

    def _snap(self):
        return {"url": self.current, "html": self.pages[self.current],
                "source": "fixture"}


class PlaywrightCDPAdapter:
    """Attach via CDP to a Chromium the user started (and logs into
    personally).  Reuses the existing context/page; never reads
    cookies or storage state, never types credentials.  If Playwright
    or the CDP endpoint is unavailable, raises
    BrowserAdapterUnavailable so the caller records BLOCKED."""
    def __init__(self, cdp_url="http://127.0.0.1:9222"):
        self.cdp_url, self._pw, self._page = cdp_url, None, None

    def connect(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            raise BrowserAdapterUnavailable(
                f"playwright_not_installed:{type(e).__name__}")
        try:
            self._pw = sync_playwright().start()
            browser = self._pw.chromium.connect_over_cdp(self.cdp_url)
            contexts = browser.contexts
            if not contexts:
                raise BrowserAdapterUnavailable(
                    "cdp_no_existing_browser_context_user_must_open_"
                    "browser_first")
            pages = contexts[0].pages
            self._page = pages[0] if pages else contexts[0].new_page()
        except BrowserAdapterUnavailable:
            raise
        except Exception as e:
            raise BrowserAdapterUnavailable(
                f"cdp_connect_failed:{type(e).__name__}:{e}")
        return self

    def goto(self, url):
        if self._page is None:
            self.connect()
        self._page.goto(url, wait_until="domcontentloaded",
                        timeout=30000)

    def snapshot(self):
        if self._page is None:
            self.connect()
        links = self._page.eval_on_selector_all(
            "a[href]",
            "els => els.slice(0,300).map(e => ({href:e.href,"
            "text:(e.innerText||'').trim().slice(0,200),"
            "title:e.title||e.getAttribute('aria-label')||''}))")
        text = self._page.evaluate(
            "() => (document.body ? document.body.innerText : '')"
            ".slice(0,20000)")
        return {"url": self._page.url, "title": self._page.title(),
                "visible_text": text, "links": links,
                "source": "live_browser",
                "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                              time.gmtime())}

    def open_entry(self, channel_id):
        self.goto(PLATFORMS[channel_id]["entry_url"])
        return self.snapshot()

    def open_search(self, channel_id, query):
        self.goto(search_url(channel_id, query))
        return self.snapshot()

    def close(self):
        # Detach Playwright only; do NOT close the user's browser.
        if self._pw is not None:
            self._pw.stop()
            self._pw, self._page = None, None


# ------------------------------------------------------------------
# Work orders for the parent agent's live-browser task.
# ------------------------------------------------------------------
def build_work_order(channel_id, query, ticket_id=None, task_key=None):
    p = PLATFORMS[channel_id]
    return {
        "work_order_id": f"b21-{channel_id}-{query}",
        "status": "BLOCKED_AWAITING_USER_LOGIN_AND_LIVE_BROWSER",
        "channel_id": channel_id, "platform_name": p["name"],
        "query": query, "mode": LOGIN_TAKEOVER,
        "ticket_id": ticket_id, "task_key": task_key,
        "entry_url": p["entry_url"],
        "search_url": search_url(channel_id, query),
        "search_url_note": "template entry point, not yet live-"
                           "verified; if it redirects, use the "
                           "in-site search box and record actual URL",
        "steps": [
            "1. 父代理 live browser 打开 entry_url",
            "2. 用户本人在浏览器亲自登录(扫码/短信均用户操作);"
            "不得索取/记录密码、验证码、Cookie、Token",
            "3. 打开 search_url(或站内搜索框输入关键词),等待结果页",
            "4. 回传 snapshot{url,title,visible_text,links[{href,"
            "text}],source:'live_browser',captured_at} 给 "
            "BrowserHandoffService.ingest_callback()",
            "5. 系统先 detect_page_state 验证 logged_in_accessible,"
            "再提取公开链接/标题/地区线索,去重登记 gate A",
        ],
        "stop_conditions": [
            "验证码/风控:立即暂停(paused_captcha)交还用户,不绕过",
            "登录过期/登录墙:paused_login_expired,重新接管登录",
            "限流:paused_rate_limit,不高频重试",
            "付费墙:停止该条,不购买不绕过",
            "用户说停止:cancelled,已完成任务不重跑",
        ],
        "callback_schema": {
            "ticket_id": "str", "channel_id": channel_id,
            "query": query,
            "snapshot": {"url": "str", "title": "str",
                         "visible_text": "str",
                         "links": [{"href": "str", "text": "str"}],
                         "source": "live_browser",
                         "captured_at": "ISO8601"},
            "forbidden_fields": ["password", "cookie", "token",
                                 "verification_code", "otp"],
        },
        "real_verification": "NOT_EXECUTED_BY_GENERIC_SUBAGENT",
    }


def build_parent_browser_work_orders(keywords=None):
    return [build_work_order(ch, q)
            for ch in ("douyin", "kuaishou", "bilibili")
            for q in (keywords or KEYWORDS)]


# ------------------------------------------------------------------
# Service: ticket <-> task <-> store binding, pause/resume/stop,
# login-expiry re-takeover, deduped gate-A ingest.
# ------------------------------------------------------------------
class BrowserHandoffService:
    def __init__(self, queue, store=None):
        self.queue, self.store = queue, store

    def _store(self):
        if self.store is None:
            from .store import SearchStore
            self.store = SearchStore()
        return self.store

    def create_handoff(self, channel_id, query, ttl_seconds=1800):
        if channel_id not in PLATFORMS:
            raise ValueError(f"unknown_browser_platform:{channel_id}")
        enq = self.queue.enqueue(channel_id, query, LOGIN_TAKEOVER)
        task = self.queue.get_task(enq["task_key"])
        if task["status"] == "completed":
            return {"task_key": enq["task_key"], "status": "completed",
                    "created": False,
                    "note": "completed task never re-run",
                    "work_order": build_work_order(
                        channel_id, query, task_key=enq["task_key"])}
        active = self.queue.active_ticket_for_task(enq["task_key"])
        if active and active["expires_at"] > time.time():
            return {"task_key": enq["task_key"],
                    "ticket_id": active["ticket_id"],
                    "status": active["state"], "created": False,
                    "work_order": build_work_order(
                        channel_id, query, active["ticket_id"],
                        enq["task_key"])}
        ticket_id = "takeover-" + uuid.uuid4().hex[:16]
        self.queue.bind_takeover_ticket(
            enq["task_key"], ticket_id, channel_id, query,
            time.time() + ttl_seconds)
        return {"task_key": enq["task_key"], "ticket_id": ticket_id,
                "status": "awaiting_user_login",
                "created": enq["created"],
                "work_order": build_work_order(
                    channel_id, query, ticket_id, enq["task_key"])}

    def create_handoffs(self, channels=("douyin", "kuaishou",
                                        "bilibili"), keywords=None):
        return [self.create_handoff(ch, q) for ch in channels
                for q in (keywords or KEYWORDS)]

    def _ticket_task(self, ticket_id):
        ticket = self.queue.get_ticket(ticket_id)
        if not ticket:
            raise ValueError(f"unknown_takeover_ticket:{ticket_id}")
        return ticket, self.queue.get_task(ticket["task_key"])

    @staticmethod
    def _check_source(snapshot, allow_fixture):
        source = (snapshot or {}).get("source")
        if source == "live_browser":
            return source
        if allow_fixture and source == "fixture":
            return source
        raise ValueError(
            "snapshot_source_not_live_browser:"
            f"{source!r}; fixture/mock cannot count as real takeover")

    def verify_login(self, ticket_id, snapshot, allow_fixture=False):
        """Accept login ONLY from page evidence, never from a user
        reply.  Captcha/expired/unknown pause or re-park the task."""
        self._check_source(snapshot, allow_fixture)
        ticket, task = self._ticket_task(ticket_id)
        if time.time() > ticket["expires_at"]:
            self.queue.update_ticket(ticket_id, "expired")
            self.queue.mark_login_expired(task["task_key"], ticket_id)
            return {"ticket_id": ticket_id, "state": "expired",
                    "detection": None,
                    "action": "relogin_required_new_ticket"}
        det = detect_page_state(ticket["channel_id"], snapshot)
        state = det["state"]
        if state == "logged_in_accessible":
            self.queue.confirm_login_verified(
                task["task_key"], ticket_id, det)
            return {"ticket_id": ticket_id,
                    "state": "user_logged_in", "detection": det}
        if state == "captcha_or_risk":
            self.pause(ticket_id, "captcha")
        elif state == "rate_limited":
            self.pause(ticket_id, "rate_limit")
        elif state in ("login_required", "login_expired"):
            self.queue.update_ticket(ticket_id, "paused_login_expired")
            self.queue.mark_login_expired(task["task_key"], ticket_id)
            return {"ticket_id": ticket_id,
                    "state": "paused_login_expired", "detection": det,
                    "action": "relogin_required_new_ticket"}
        else:  # unknown / paywall: fail closed, hand back to user
            self.pause(ticket_id, "user_action")
        return {"ticket_id": ticket_id,
                "state": self.queue.get_ticket(ticket_id)["state"],
                "detection": det}

    def begin_search(self, ticket_id):
        ticket, task = self._ticket_task(ticket_id)
        if ticket["state"] not in ("user_logged_in",
                                   "paused_captcha",
                                   "paused_rate_limit",
                                   "paused_user_action"):
            raise ValueError(
                f"cannot_begin_search_from:{ticket['state']}")
        if task["status"] == "paused":
            self.queue.resume_paused_to_running(task["task_key"])
        self.queue.update_ticket(ticket_id, "searching_in_session")
        self.queue.heartbeat(task["task_key"])
        return "searching_in_session"

    def pause(self, ticket_id, reason):
        mapping = {"captcha": "paused_captcha",
                   "rate_limit": "paused_rate_limit",
                   "user_action": "paused_user_action",
                   "login_expired": "paused_login_expired"}
        if reason not in mapping:
            raise ValueError(f"invalid_pause_reason:{reason}")
        ticket, task = self._ticket_task(ticket_id)
        self.queue.update_ticket(ticket_id, mapping[reason],
                                 pause_reason=reason)
        if reason == "login_expired":
            self.queue.mark_login_expired(task["task_key"], ticket_id)
        else:
            self.queue.pause_task(task["task_key"], reason)
        return mapping[reason]

    def resume(self, ticket_id, snapshot, allow_fixture=False):
        """Resume only after fresh page evidence of logged-in state."""
        ticket, _ = self._ticket_task(ticket_id)
        if ticket["state"] == "paused_login_expired":
            raise ValueError("login_expired_relogin_new_ticket_required")
        result = self.verify_login(ticket_id, snapshot,
                                   allow_fixture=allow_fixture) \
            if ticket["state"] == "awaiting_user_login" else None
        if result is not None:
            if result["state"] != "user_logged_in":
                return result
        else:
            self._check_source(snapshot, allow_fixture)
            det = detect_page_state(ticket["channel_id"], snapshot)
            if det["state"] != "logged_in_accessible":
                return {"ticket_id": ticket_id,
                        "state": ticket["state"], "detection": det,
                        "action": "still_blocked_do_not_search"}
            self.queue.update_ticket(ticket_id, "user_logged_in")
        self.begin_search(ticket_id)
        return {"ticket_id": ticket_id,
                "state": "searching_in_session"}

    def stop(self, ticket_id):
        ticket, task = self._ticket_task(ticket_id)
        if task["status"] == "completed":
            return {"ticket_id": ticket_id, "state": "completed",
                    "note": "completed task unchanged"}
        self.queue.update_ticket(ticket_id, "cancelled")
        self.queue.cancel_task(task["task_key"])
        return {"ticket_id": ticket_id, "state": "cancelled"}

    def relogin(self, ticket_id, ttl_seconds=1800):
        """Login expired: supersede old ticket, bind a fresh one to
        the SAME task (task/results/history are not lost)."""
        ticket, task = self._ticket_task(ticket_id)
        if task["status"] == "completed":
            raise ValueError("completed_task_never_rerun")
        new_id = "takeover-" + uuid.uuid4().hex[:16]
        self.queue.update_ticket(ticket_id, "expired",
                                 superseded_by=new_id)
        self.queue.bind_takeover_ticket(
            task["task_key"], new_id, ticket["channel_id"],
            ticket["query_text"], time.time() + ttl_seconds)
        return {"task_key": task["task_key"], "ticket_id": new_id,
                "superseded_ticket_id": ticket_id,
                "status": "awaiting_user_login",
                "work_order": build_work_order(
                    ticket["channel_id"], ticket["query_text"], new_id,
                    task["task_key"])}

    def ingest(self, ticket_id, snapshot, allow_fixture=False):
        """Verify page state again, extract, dedup-register gate A,
        complete task+ticket.  Blocked states pause, never ingest."""
        source = self._check_source(snapshot, allow_fixture)
        ticket, task = self._ticket_task(ticket_id)
        if ticket["state"] not in ("user_logged_in",
                                   "searching_in_session"):
            raise ValueError(
                f"cannot_ingest_from:{ticket['state']};"
                "verify_login_first")
        if ticket["state"] == "user_logged_in":
            self.begin_search(ticket_id)
        det = detect_page_state(ticket["channel_id"], snapshot)
        if det["state"] != "logged_in_accessible":
            reason = {"captcha_or_risk": "captcha",
                      "rate_limited": "rate_limit",
                      "login_required": "login_expired",
                      "login_expired": "login_expired"}.get(
                          det["state"], "user_action")
            self.pause(ticket_id, reason)
            return {"ticket_id": ticket_id, "ingested": 0,
                    "state": self.queue.get_ticket(ticket_id)["state"],
                    "detection": det,
                    "action": "paused_no_results_ingested"}
        candidates = extract_search_results(
            ticket["channel_id"], snapshot, ticket["query_text"])
        store = self._store()
        run_id = store.record_run(
            channel_id=ticket["channel_id"],
            query_text=ticket["query_text"],
            interface=f"login_takeover_browser:{source}",
            status=("searched_found_candidate" if candidates
                    else "searched_no_result"),
            result_count=len(candidates),
            candidate_count=len(candidates),
            note=("FIXTURE test ingest, not real platform data"
                  if source == "fixture" else
                  "live-browser login takeover; public links only"))
        imported = []
        for cand in candidates:
            imported.append({**store.import_candidate(
                run_id, {**cand, "search_keyword":
                         ticket["query_text"]},
                submitted_by="s05b21-browser-handoff"),
                "url": cand["url"], "title": cand["title"]})
        result = {"ticket_id": ticket_id, "task_key": task["task_key"],
                  "channel_id": ticket["channel_id"],
                  "query": ticket["query_text"], "source": source,
                  "is_real_platform_data": source == "live_browser",
                  "candidates_extracted": len(candidates),
                  "new_candidates": sum(
                      1 for i in imported
                      if i["dedup_status"] == "new"),
                  "duplicates_linked": sum(
                      1 for i in imported
                      if i["dedup_status"] != "new"),
                  "imported": imported, "gate": "A",
                  "detection_state": det["state"]}
        self.queue.complete(task["task_key"], result)
        self.queue.update_ticket(ticket_id, "completed",
                                 result_json=json.dumps(
                                     result, ensure_ascii=False))
        return {**result, "state": "completed"}

    def ingest_callback(self, payload, allow_fixture=False):
        """Parent live-browser callback entry point (see work order
        callback_schema).  Rejects credential fields recursively."""
        _reject_secrets(payload)
        ticket_id = payload.get("ticket_id")
        snapshot = payload.get("snapshot")
        if not ticket_id or not isinstance(snapshot, dict):
            raise ValueError("callback_requires_ticket_id_and_snapshot")
        ticket, _ = self._ticket_task(ticket_id)
        if payload.get("channel_id") not in (None,
                                             ticket["channel_id"]):
            raise ValueError("callback_channel_mismatch")
        if payload.get("query") not in (None, ticket["query_text"]):
            raise ValueError("callback_query_mismatch")
        # A callback snapshot is the search page: verify-then-ingest
        # in one step only if ticket already verified; otherwise the
        # same snapshot must first prove logged-in state.
        if ticket["state"] == "awaiting_user_login":
            verified = self.verify_login(
                ticket_id, snapshot, allow_fixture=allow_fixture)
            if verified["state"] != "user_logged_in":
                return {"ticket_id": ticket_id, "ingested": 0,
                        **verified}
        return self.ingest(ticket_id, snapshot,
                           allow_fixture=allow_fixture)
