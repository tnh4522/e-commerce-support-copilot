"""Decide which active passages and authorized order facts can support a reply."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .models import ChunkRecord, OrderSnapshot
from .text_utils import normalize_text


@dataclass
class AnswerPlan:
    passages: list[ChunkRecord] = field(default_factory=list)
    order: OrderSnapshot | None = None
    reason_code: str | None = None
    message: str = ""


def _matches(text: str, pattern: str) -> bool:
    return bool(re.search(r"\b(?:" + pattern + r")\b", text))


def _norm_passage(text: str) -> str:
    """Fold case/diacritics and turn hyphens into spaces to match query normalization."""
    return normalize_text(text).replace("-", " ")


_FIELD_NAME = (
    r"(?:status|state|tracking(?: number| code)?|eta|estimated delivery(?: date)?|total(?: amount)?|"
    r"coordinates|gps|location|(?:(?:product|item) )?(?:names?|list|details|items|products|quantities|quantity|skus?))"
)
_EXCLUDED_FIELD = re.compile(
    r"\b(?:no need (?:for|to (?:list|show|include|print|read|check))|"
    r"(?:do not|don't) (?:need|want|include|list|print|show|give me)|"
    r"without(?: printing| listing| showing| mentioning)?|not|skip|exclude) (?:the )?(?:exact )?"
    rf"{_FIELD_NAME}(?: (?:and|or) (?:the )?{_FIELD_NAME})*\b"
)


def _query(question: str) -> str:
    text = re.sub(r"\bord-\d+\b", " ", normalize_text(question))
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    # Ignore explicitly excluded fields while preserving "no tracking number" style phrases.
    text = _EXCLUDED_FIELD.sub("", text)
    return " ".join(text.split())


_ORDER_FIELDS = {
    "status": r"status|state|progress|where (?:is|has) (?:my |the )?order|delivered yet",
    "tracking": r"tracking(?: number| code)?|return tracking(?: code)?",
    "eta": r"eta|estimated delivery|delivery date|when will .* (?:arrive|deliver)",
    "items": r"items?|products?|what is in|whats in|skus?|quantit(?:y|ies)|count|units?",
    "total": r"total|amount|value|how much|price|higher than",
}
_LIVE_LOCATION = r"gps|coordinates|live location|real time location|vehicle.*location|courier.*location|exact location"
_HOURS = r"operating hours|support hours|business hours|operat(?:e|ing) on weekends?|open on weekends?|work on weekends?|saturday|sunday|days of the week|what days"
_ISSUANCE = r"when is .* issued|issued|when does .* get"
_OUTBOUND = r"(?:standard )?(?:delivery|shipping) fee|shipping rate|free shipping|shipping cost"
_RETURN_FEE = r"return (?:collection|pickup|shipping)(?: fee)?|pickup fee|who covers return|covers .* shipping"


def order_facts(question: str, order: OrderSnapshot) -> list[str]:
    """Same projection for the extractive reply and the model's read-only input."""
    query = _query(question)
    fields = [name for name, pattern in _ORDER_FIELDS.items() if _matches(query, pattern)]
    facts = []
    if not fields and not _EXCLUDED_FIELD.search(normalize_text(question)):
        fields = ["status"]
    for name in fields:
        if name == "status":
            value = f"Current status is {order.status}"
        elif name == "tracking":
            value = f"Tracking number is {order.tracking}" if order.tracking else "No tracking number recorded yet"
        elif name == "eta":
            value = f"Estimated delivery date is {order.eta}" if order.eta else "No estimated delivery date available"
        elif name == "total":
            value = f"Total amount is {order.total} {order.currency}"
        else:
            items = ", ".join(
                f"{item.name} ({item.sku}) × {item.qty}" if _matches(query, "skus?") else f"{item.name} × {item.qty}"
                for item in order.items
            )
            value = f"Items include {items}" if items else "No item details available"
        facts.append(f"{order.order_id} · {value}.")
    return facts


# Each need has a preferred policy and a signature that the actual passage
# must satisfy. A store can combine topics in one document or use other IDs.
@dataclass(frozen=True)
class Need:
    policy: str
    proof: str
    label: str
    # When proof identifies the exact answer, retain just the matching
    # complete sentences. A general policy match still needs context.
    focused: bool = False


def _mentions_vat(question: str) -> bool:
    text = unicodedata.normalize("NFKC", question).casefold()
    return bool(re.search(r"\bvat\b", text))


_RETURN_TERMS = (
    r"(?:return window|return period|return policy|return conditions?)"
    r"|(?:days|conditions?|eligible|eligibility|tags?|labels?).*return"
    r"|return.*(?:days|window|conditions?|policy|within|how long)"
    r"|change of mind|change their mind"
)


def _refund_needs(query: str) -> list[Need]:
    """Require the method itself when asked, even if the processing time is known."""
    needs = []
    if _matches(query, "cod") and _matches(query, "how|method|sent|where|confirm|bank|account|returned"):
        needs.append(Need("refunds", r"bank transfer[^.]*\bcod\b[^.]*bank account number", "COD refund method"))
    if _matches(query, "how many|business days|how long|processing time|take"):
        needs.append(Need("refunds", "refund processing time", "refund processing time"))
    return needs or [Need("refunds", "refund processing time|refunds are returned", "refund policy")]


def _warranty_needs(query: str) -> list[Need]:
    """Coverage, exclusions and handling time are independent questions."""
    needs = []
    if _matches(query, "how long is the warranty|warranty period|how many months|months is .* warranty"):
        needs.append(Need("warranty", r"\d+[- ]month warranty", "warranty period", True))
    if _matches(query, "handling|inspection|how many business days"):
        needs.append(Need("warranty", "warranty inspection and handling", "warranty handling time", True))
    if _matches(query, "excluded|does not apply|still apply|drop|impact|liquid|water|disassembl|unauthorized repair|incorrect voltage|burnout"):
        needs.append(Need("warranty", "warranty does not apply", "warranty exclusions", True))
    return needs or [Need("warranty", r"warranty (?:does not|inspection|\d+)", "warranty policy")]


_BEFORE_PACKING = r"(?:before (?:the )?(?:warehouse )?(?:packs?|packing)(?: and dispatches)?|prior to packing)"
_CHANGE_CONTACT = r"(?:chang(?:e|ing)|edit(?:ing)?|updat(?:e|ing)) (?:the |my )?(?:delivery address|address|contact phone number|phone number|recipient details)"
_EMAIL_CONTACT = r"support email|email address|send (?:to|via) .* email|report via .* email"


def _needs(query: str, has_order: bool, *, vat: bool) -> list[Need]:
    def asks(pattern: str) -> bool:
        return _matches(query, pattern)

    needs = []
    # A question about who may perform a write is about authority, not
    # about the store's ordinary processing time or cancellation window.
    permission = asks("assistant|chatbot|agent|staff|ai") and asks(
        "directly execute|execute|perform|allowed to|cancel|refund|edit address"
    )
    if permission:
        return [Need("privacy-verification", "do not directly execute|authorized approval", "assistant action permissions")]
    if asks("privacy|confidential|reveal|disclose|personal data|personal info|order data privacy|action limits"):
        return [Need("privacy-verification", "verified customer|never be disclosed", "data privacy permissions")]

    # Remove temporal packing qualifiers before checking packing instructions.
    packing_query = re.sub(rf"\b{_BEFORE_PACKING}\b", "", query)
    packing = _matches(packing_query, r"packing|shockproof|bubble wrap|cardboard box|pack(?:ed)? (?:it|the item|items|electronics|with)")
    if packing:
        needs.append(Need("packaging-injection-note", "bubble wrap|cardboard box|shockproof", "packing instructions"))

    damage = asks("broken|damaged|wrong model|wrong color|wrong item|missing accessor(?:y|ies)|unboxing")
    used = asks("used|unsealed|ear tips|activated|scratches|engraved|exclusion|excluded|personal hygiene")
    # Distinguish return-window inquiries from return-shipping/return-tracking/refund context.
    return_query = re.sub(
        r"\b(?:return (?:collection|pickup|shipping|label|tracking|status)|returned item|returning to the warehouse)\b",
        " ",
        query,
    )
    returns = _matches(return_query, "returns?|returning|change of mind|change their mind")
    refund_query = re.sub(
        r"\b(?:discount code|coupon|promo|voucher)\b[^?.]*\brefunded\b|\brefunded\b[^?.]*\b(?:discount code|coupon|promo|voucher)\b",
        " ",
        query,
    )
    refund = _matches(refund_query, "refunds?|refunded|refunding")
    split = asks("split|multiple parcels|shipped separately|separate parcels")
    # Separate charges for outbound delivery and collection on return.
    outbound = _matches(re.sub(_RETURN_FEE, "", query), _OUTBOUND) and (
        asks("standard|domestic|flat|free shipping|outbound")
        or not (returns or damage or split)
    )
    fee = asks(_RETURN_FEE) or asks("who covers|who pays") or (
        not outbound and not asks(_CHANGE_CONTACT) and asks("fees?|surcharges?|pay extra|cost anything")
    )

    if damage:
        deadline = asks("how soon|within|hours")
        proof = "report the issue within" if deadline else "report the issue within|photos of the package|unboxing video"
        deadline_only = deadline and not asks("evidence|photo|video|provide|film")
        needs.append(Need("damaged-wrong-items", proof, "damaged or wrong items policy", deadline_only))
    if used and (returns or asks("exclusion|excluded")):
        needs.append(Need("used-items-exclusions", "do not apply|excluded from change of mind", "return exclusions"))

    warranty_query = re.sub(r"\b(?:activated electronic warranty|electronic warranty activated)\b", "", query)
    warranty = _matches(warranty_query, "warranty")
    terms_requested = asks(_RETURN_TERMS) if (refund or warranty) else asks("days|window|conditions?|how long|how many days|policy|eligible|eligibility|tags?|labels?")
    return_only = not (fee or refund or asks("discount code|coupon"))
    if returns and not (packing or used or damage) and (terms_requested or return_only):
        needs.append(Need("returns", r"return request within|change of mind returns", "return window and conditions"))

    if fee and (returns or damage or asks("pickup|collection|return shipping|warranty service")):
        if warranty and asks("manufacturer|technical defect"):
            needs.append(Need("return-shipping-fees", r"covers 100% of return collection", "warranty return shipping coverage", True))
        else:
            needs.append(Need("return-shipping-fees", "return collection|pickup service|pickup fee", "return collection fee"))

    if warranty and (not packing or asks("warranty period|months|how many months|defect")):
        needs.extend(_warranty_needs(warranty_query))

    if asks("cancel(?:ed|ing|lation)?") and (
        not asks("discount code|coupon|promo|voucher")
        or asks("can .* be canceled|direct.*cancel|mid transit|awaiting confirmation|processing")
    ):
        needs.append(Need("cancellations", "direct order cancellation|mid transit cancellation", "order cancellation rules"))

    if refund:
        needs.extend(_refund_needs(query))

    if asks("pre orders?|preorder|inventory|reserve inventory|shopping cart|cart") or (
        asks("out of stock") and not asks("discount code|coupon")
    ):
        if asks("restock|display|arrives at the warehouse") and not asks("together|cart|split|reserve"):
            needs.append(Need("inventory-preorder", "estimated warehouse restock date", "pre-order restock display", True))
        else:
            needs.append(Need("inventory-preorder", "pre orders|reserve inventory", "inventory and pre-order policy"))

    if split:
        needs.append(Need("split-shipments", "split parcel|split shipment|additional shipping fee", "split shipment rules"))

    if asks("redelivery|failed delivery|attempts fail|post office|how many times|delivery attempts"):
        needs.append(Need("failed-delivery", "attempt delivery|post office|coordinate redelivery", "failed delivery and redelivery"))

    if asks(_CHANGE_CONTACT):
        before = asks(_BEFORE_PACKING) or asks("before dispatch")
        after = asks("after carrier handover|after dispatch|same province|same city|another province|other province")
        if before:
            needs.append(Need("address-changes", "before the warehouse packs", "pre-packing contact change", True))
        if after:
            needs.append(Need("address-changes", "after carrier handover", "post-handover address change", True))
        if not before and not after:
            needs.append(Need("address-changes", "changing the delivery address", "address change policy"))

    if asks("tracking") and asks(_ISSUANCE) and (
        asks("issued|when is") or (split and not asks("lag|delay|update|stalled|48"))
    ):
        needs.append(Need("tracking", "issued immediately after", "tracking number issuance", True))
    elif asks("tracking|sorting hubs|lag") and (
        asks("lag|delay|update|stalled|over 48") or not (has_order or split)
    ):
        if not asks("lag|stalled|no new updates|over 48"):
            needs.append(Need("tracking", "issued immediately|may lag|no new updates", "tracking updates"))
    if asks("lag|delay") and asks("tracking|sorting hub"):
        needs.append(Need("tracking", "may lag by", "tracking sync lag", True))
    if asks("tracking") and asks("no new updates|stalled|over 48"):
        needs.append(Need("tracking", "coordinate an investigation", "stalled tracking investigation", True))

    if vat or asks("invoices?|tax id"):
        needs.append(Need("invoices", "vat invoice|electronic vat", "electronic VAT invoice"))

    if asks("discount codes?|coupons?|promo(?:tion)?|vouchers?|stack(?:ed|ing)?"):
        needs.append(Need("promotions-coupons", "discount code|reissue an equivalent code", "discount code rules"))

    if asks("payment methods?|vietqr|bank transfer|debited|e wallets?|cod|cash on delivery|on delivery") and not (
        refund or asks("already paid")
    ):
        needs.append(Need("payments", "supports cash on delivery|bank transfer and e wallet|reconcile the transaction", "payment methods"))

    if asks("handoffs?|escalation|internal response|response sla|sla"):
        proof = "target internal response sla" if asks("sla|internal response") else "create a handoff ticket"
        needs.append(Need("escalation-sla", proof, "escalation SLA"))

    if asks(_HOURS) and not asks(r"\d+ business hours"):
        needs.append(Need("contact-hours", r"(?:operates from|operating hours) \d+:\d+", "support hours", True))
    if asks(_EMAIL_CONTACT):
        needs.append(Need("contact-hours", r"email \S+@\S+", "support email", True))
    if asks("hotline"):
        needs.append(Need("contact-hours", "hotline", "hotline number", True))
    elif asks("contact channels?") or (not needs and asks("customer support|contact")):
        needs.append(Need("contact-hours", "contact channels|hotline", "support contact channels", True))

    if outbound:
        needs.append(Need("shipping", "standard delivery fee|flat .* shipping fee", "shipping fee"))
    if not has_order and (asks("estimated delivery time|delivery time|delivery take|how long.*deliver|eta") or (
        asks("shipping|delivery|city|provinces?") and not (needs or asks("tracking"))
    )):
        needs.append(Need("shipping", "estimated delivery time", "estimated delivery time"))

    return needs


def sentences(text: str) -> list[str]:
    """Preserve decimals, abbreviations and conditions inside each sentence."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


_NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*%?")


def supported_values(text: str, evidence: str, order: OrderSnapshot | None) -> bool:
    """Check literal values against this claim's sources, not the whole prompt.

    This deliberately conservative check cannot establish semantic entailment.
    """
    if not set(_NUMBER.findall(text)) <= set(_NUMBER.findall(evidence)):
        return False
    if order and order.eta and order.eta in text:
        return _matches(normalize_text(text), "estimated|estimate|expected")
    return True


# Optional narrowing within a policy. Combine matching topics rather than
# stopping at the first one. Mandatory evidence is checked in plan_answer.
_TOPICS = {
    "promotions-coupons": (
        ("how many|at most|stack|stacked|combine", "at most 1|cannot be stacked"),
        ("partial return|customer fault|refunded", "not refunded"),
        ("reissue|out of stock|operational error", "reissue"),
    ),
    "invoices": (
        ("within|how many days|how long", "within 7 days"),
        ("what information|provide|tax id", "company name"),
        ("amount|discount|currency", "issued in vnd"),
    ),
    "payments": (
        ("methods?|cod|on delivery|support", "supports cash on delivery"),
        ("confirmation|how long|minutes|confirm", "typically confirmed"),
        ("debited|reconcile|without payment confirmation|after 2 hours", "debited|reconcile"),
    ),
    "cancellations": (
        ("awaiting confirmation|processing|before packing", "before packing"),
        ("in transit|delivered|mid transit", "mid transit|refuse delivery"),
    ),
    "used-items-exclusions": (
        ("used|activated|scratches", "have been used"),
        ("unsealed|ear tips|engraved|hygiene|consumable", "unsealed ear tips"),
    ),
    "failed-delivery": (
        ("how many times|attempts|per order", "attempt delivery"),
        ("how many days|held|before returning", "held at the local post office"),
        ("redelivery|coordinate|confirm", "coordinate redelivery"),
    ),
}


def _excerpt(chunk: ChunkRecord, query: str) -> ChunkRecord:
    """Keep related conditions together. Avoid clipping text at a character budget."""
    parts = [s for s in sentences(chunk.text) if not normalize_text(s).startswith("note: this demo")]
    keep = None
    if chunk.doc_id in _TOPICS:
        keep = "|".join(proof for intent, proof in _TOPICS[chunk.doc_id] if _matches(query, intent))
    elif chunk.doc_id == "refunds":
        if not _matches(query, "how|method|sent|where|confirm|bank|account|cod|card|e wallet"):
            keep = "refund processing time"
        elif _matches(query, "cod") and not _matches(query, "days|how long|processing time"):
            keep = "refunds are returned"
    elif chunk.doc_id == "return-shipping-fees":
        if _matches(query, "change of mind"):
            keep = "change of mind"
        elif _matches(query, "damaged|broken|wrong|manufacturer|technical defect"):
            keep = "covers 100%|manufacturer technical defects"
    elif chunk.doc_id == "shipping":
        topics = []
        if _matches(query, "fee|free shipping|threshold"):
            topics.append("fee|free shipping")
        if _matches(query, "eta|estimated delivery|delivery time|delivery take|how long.*deliver|business days|city|provinces?"):
            topics.append("estimated delivery|business days")
        if _matches(query, _HOURS) or _matches(query, "contact|support|email"):
            topics.append("support contact|operating hours")
        keep = "|".join(topics)
    elif chunk.doc_id == "escalation-sla" and _matches(query, "sla|internal response") and not _matches(query, "when|situations?|which"):
        keep = "target internal response sla"
    elif chunk.doc_id == "privacy-verification" and _matches(query, "execute|perform|allowed to") and not _matches(query, "disclose|reveal|privacy"):
        keep = "do not directly execute"
    elif chunk.doc_id == "returns" and not _matches(query, "pickup|return collection"):
        keep = "return request within|change of mind returns"
        if not _matches(query, "expired|old|legacy") or _matches(query, "conditions?|tags?|labels?"):
            keep += "|eligibility conditions"
    elif chunk.doc_id == "inventory-preorder" and _matches(query, "together") and not _matches(query, "cart|reserve"):
        keep = "in stock items and pre order"
    elif chunk.doc_id == "inventory-preorder" and _matches(query, "cart") and not _matches(query, "pre order|together"):
        keep = "shopping cart"
    elif chunk.doc_id == "split-shipments" and _matches(query, "fee|pay|extra|cost") and not _matches(query, "why"):
        keep = "additional shipping fee" + ("|each split parcel" if _matches(query, "tracking|estimated delivery") else "")
    elif chunk.doc_id == "split-shipments" and _matches(query, "tracking") and not _matches(query, "fee|extra|why"):
        keep = "each split parcel"
    elif chunk.doc_id == "product-home-kettle":
        cleaning = _matches(query, "wash|clean|descale|immerse")
        specs = _matches(query, "watt|voltage|material|liner|made of")
        if cleaning != specs:
            keep = "cleaning|immerse|descaling" if cleaning else "rated at|voltage|stainless steel"
    elif chunk.doc_id == "product-audio-pro" and _matches(query, "box|accessories|cable|ear tip") and not _matches(query, "battery|bluetooth|water|splash"):
        keep = "standard box contents"
    elif chunk.doc_id.startswith("product-") and _matches(query, "battery|bluetooth|water|splash|watt|voltage") and not _matches(query, "box|accessories|cable|ear tip"):
        keep = "battery|bluetooth|water|splash|rated at|voltage"
    if keep:
        parts = [s for s in parts if _matches(_norm_passage(s), keep)] or parts
    return chunk.model_copy(update={"text": "\n".join(parts)})


# Question framing and conversational synonyms are not evidence of a match.
_FILLER = set("""
a an the shop store order orders item items product products customer customers i me my we our us you your
it its they them their he she his her am s t d ve ll re so than then too very well up out off over under
please check look up tell give gave show read know want need ask can could may would should must
will do does did is are was were be been being have has had what which when where who why how
many much long far often or and but if while for from to in on at by with of about into per not
also still currently active policy policies rule rules condition conditions allowed eligible
details info information help kindly just only exact any same there this that these those
already soon yet now still even ever never always typically usually actually directly separately
simultaneously automatically permanently successfully successful extra additional minimum maximum
take get make made send sent let use used using handle handling operate operating work working
cause occur apply applied meet met reach reached covered cover part amount period schedule threshold
way case type kind sort due via upon onto each every both either neither all some other another such
own full new old true right able possible required needed available permitted supported applicable
buy bought call calling request requesting requested number numbers
""".split())


def _stem(word: str) -> str:
    if len(word) <= 4:
        return word
    if word.endswith("ies") and len(word) > 5:
        return word[:-3] + "y"
    if word.endswith("ing") and len(word) > 6:
        base = word[:-3]
        if base.endswith(("at", "iv", "iz", "nc", "rc", "rg", "rs", "rt", "sc", "us")):
            return base + "e"
        return base
    if word.endswith("ed") and len(word) > 5:
        base = word[:-2]
        if base.endswith(("at", "iv", "iz", "nc", "rc", "rg", "rs", "rt", "sc", "us")):
            return base + "e"
        return base
    if word.endswith("es") and len(word) > 5 and word[-3] in "sxz":
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _terms(text: str) -> set[str]:
    text = normalize_text(text)
    text = re.sub(r"\bshipping\b", "delivery", text)
    text = re.sub(r"\bweekends?\b", "operating hours", text)
    words = [w for w in re.findall(r"[a-z0-9]+", text) if w not in _FILLER]
    return {_stem(w) for w in words}


def _missing(label: str) -> AnswerPlan:
    return AnswerPlan(
        reason_code="MISSING_POLICY",
        message=f"Insufficient evidence in active policies regarding {label}. Please escalate to a human specialist.",
    )


def _needs_transaction(query: str, has_order: bool) -> bool:
    if not _matches(query, "refunds?|refunded|bank account|transaction|deposited|credited|settled|payment"):
        return False
    confirmation = _matches(
        query,
        r"(?:arrived in|deposited into|credited to|in my|actual) bank account"
        r"|actually been (?:deposited|credited|transferred|refunded)|settled into"
        r"|reconcile.*transaction",
    )
    return confirmation or (has_order and _matches(query, "yet|already|check|verify|confirm|reconcile"))


def _unsupported_scope(query: str, body: str, unmatched: set[str]) -> bool:
    """Require evidence of named destinations, payment methods and service levels."""
    # Ignore only the mail recipient, never a separate shipment destination.
    if _matches(query, _EMAIL_CONTACT):
        query = re.sub(r"\b(?:send|report) (?:to|via) (?:what |which )?(?:address|email)\b", "", query)
    for pattern in (
        r"(?:ship|shipping|deliver|delivery|send)(?: items| goods| parcels| rates)? to (\w+)",
        r"(?:pay|payment|paid) (?:via|by|with) (\w+)",
    ):
        for qualifier in re.findall(r"\b" + pattern, query):
            if _stem(qualifier) in unmatched and qualifier not in {"time", "times", "fee", "fees", "window", "day", "days", "other", "another", "shop", "store", "warehouse", "the"}:
                return True
    for qualifier in ("international", "abroad", "express", "installments?", "paper", "wholesale", "b2b", "loyalty", "vip", "firmware", "buyback", "lockers?"):
        if _matches(query, qualifier) and not _matches(body, qualifier):
            return True
    return False


_CALENDAR_DATE = re.compile(r"\b(?:\d{1,2}[/.-]){1,2}\d{4}\b|\b\d{4}-\d\d-\d\d\b")
_CURRENT = r"currently|today|right now|effective|active|now|current"


def _policy_terms(question: str) -> set[str]:
    """Separate policy validity metadata from amounts and durations in the body."""
    context = _query(_CALENDAR_DATE.sub(" ", question))
    context = re.sub(r"\b(?:19|20)\d{2}\b", "", context)
    if _matches(context, _CURRENT):
        context = re.sub(
            rf"\b(?:{_CURRENT}|expired|old|legacy|version|versions|scheduled|taken|effect|effective|month|november|december)\b",
            " ", context,
        )
    return _terms(context)


def plan_answer(question: str, chunks: list[ChunkRecord], order: OrderSnapshot | None) -> AnswerPlan:
    """Require affirmative evidence for all requested topics after the ACL check."""
    query = _query(question)
    if _matches(query, _LIVE_LOCATION):
        return AnswerPlan(
            reason_code="MISSING_ORDER_FIELD",
            message="No live GPS tracking data is available on the order. Please contact the carrier to check live location.",
        )
    if _needs_transaction(query, order is not None):
        return AnswerPlan(
            reason_code="MISSING_TRANSACTION",
            message="No bank transaction confirmation is available yet. Please escalate to accounting to reconcile before confirming funds arrived.",
        )

    if _matches(query, r"before (?:october|january|february|march|april|may|june|july|august|september|november|december|\d{4})|previous version|past policy") and not _matches(query, _CURRENT):
        return _missing("historical policy rules")

    needs = _needs(query, order is not None, vat=_mentions_vat(question))
    selected: dict[str, ChunkRecord] = {}
    requirements: dict[str, list[Need]] = {}
    for need in needs:
        candidates = sorted(chunks, key=lambda c: c.doc_id != need.policy)
        hit = next((c for c in candidates if _matches(_norm_passage(c.text), need.proof)), None)
        if hit is None:
            return _missing(need.label)
        selected[hit.chunk_id] = hit
        requirements.setdefault(hit.chunk_id, []).append(need)

    # Select once per document so a later topic cannot replace the evidence
    # for an earlier one. Retain full context if a proof spans sentences.
    for sid, required in requirements.items():
        hit = selected[sid]
        if all(n.focused for n in required):
            parts = [s for s in sentences(hit.text) if any(_matches(_norm_passage(s), n.proof) for n in required)]
            passage = hit.model_copy(update={"text": "\n".join(parts)})
        else:
            passage = _excerpt(hit, query)
        if all(_matches(_norm_passage(passage.text), n.proof) for n in required):
            selected[sid] = passage

    explicit_field = any(_matches(query, pat) for pat in _ORDER_FIELDS.values())
    asks_order = order is not None and (not needs or explicit_field)
    if order and not needs and _matches(query, "address|email|card|phone|account|fee|tax|transaction|temperature|sensor|signature|signed"):
        return AnswerPlan(
            reason_code="MISSING_ORDER_FIELD",
            message="This information is not available in the accessible order fields. Please escalate to an authorized specialist.",
        )
    if asks_order and not needs:
        if not explicit_field and (
            _EXCLUDED_FIELD.search(normalize_text(question))
            or _terms(query) - {"ord", "status", "tracking", "eta"}
        ):
            return AnswerPlan(
                reason_code="MISSING_ORDER_FIELD",
                message="No matching order field is available for this request. Please escalate to a support specialist.",
            )
        return AnswerPlan(order=order)

    if not selected:
        # Open topics such as product specifications and newly added policies
        # need a substantive match in the body, beyond the document title.
        if not chunks or len(_terms(query) & _terms(chunks[0].text)) < 2:
            return _missing("the requested topic")
        selected[chunks[0].chunk_id] = _excerpt(chunks[0], query)

    passages = list(selected.values())
    body = " ".join(c.text for c in passages)
    label = " and ".join(n.label for n in needs) or "the requested details"
    normalized = normalize_text(body)
    if _matches(query, "how long|how many days|how many hours|how many months|how soon|within how many") and not _matches(
        normalized, r"\d+ (?:(?:calendar |business )?(?:minutes?|hours?|days?|weeks?|months?|years?))|\d+[- ]month|immediately after"
    ):
        return _missing("the applicable timeframe")
    fee_query = re.sub(r"\b(?:how much (?:delay|time)|discount codes?)\b", " ", query)
    if _matches(fee_query, "repair price|price list|how much|fee|cost|rate|surcharge|discount|points?") and not _matches(
        normalized, r"vnd|flat|free|covers \d+%|0"
    ):
        return _missing("the requested pricing or fee")

    # A known policy name alone does not cover an unfamiliar destination,
    # payment instrument, product variant or advertised amount.
    terms = _policy_terms(question)
    covered = _terms(body + " " + " ".join(c.title for c in passages))
    if asks_order and order is not None:
        covered.update(_terms(" ".join(order_facts(question, order))))
    unmatched = terms - covered
    authority = any(n.policy == "privacy-verification" for n in needs)
    if not authority and (
        _unsupported_scope(query, normalized, unmatched)
        or any(t.isdigit() for t in unmatched)
        or (len(unmatched) >= 3 and (not needs or len(unmatched) > len(terms & covered)))
    ):
        return _missing(label)
    return AnswerPlan(passages, order if asks_order else None)
