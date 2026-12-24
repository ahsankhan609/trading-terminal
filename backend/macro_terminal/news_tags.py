"""Which instruments a news item is about, and whether it is urgent. Only rules, no model."""

import re
from dataclasses import dataclass
from functools import cache

from . import news_names
from .news_names import Names

ENOUGH = 0.5  # below this, an instrument is only mentioned in passing
IN_TEXT = 0.4  # a word in the text counts less than one in the headline
OFTEN_IN_TEXT = 0.65  # but more when it comes back
OFTEN = 3

# "XAU/USD" is about gold and "BTC-USD" about Bitcoin, and not about the dollar.
PAIRS = re.compile(r"\b[A-Z]{3,5}/[A-Z]{3,4}\b|\b[A-Z]{3,5}-USD[TC]?\b")
US = r"\b(?:U\.S\.|US|United States|American?)\b"
OTHER_DOLLARS = re.compile(
    r"(?i)\b(?:australian|new zealand|canadian|hong kong|singapore|taiwan|aussie|kiwi) dollars?\b"
)

# Small letters in the text match small letters only where (?i:…) says so: "Fed" is not "fed".
TOPICS = {
    name: re.compile(pattern)
    for name, pattern in {
        "gold": r"(?i:\b(?:gold|bullion)\b(?![- ](?:medal|card|coast|cup|rush|star|standard|glove))"
        r"|\bXAU)",
        "silver": r"(?i:\bsilver\b(?![- ](?:medal|lining|spring|lake|screen|star))|\bXAG)",
        "oil": r"(?i:(?<!olive )(?<!palm )(?<!cooking )(?<!edible )(?<!vegetable )(?<!essential )"
        r"\b(?:oil|crude|brent)\b|\bOPEC\b|strait of hormuz)|\bWTI\b",
        "gas": r"(?i:\bnatural gas\b|\bnat ?gas\b|\bLNG\b|\bhenry hub\b|\bXNG)",
        "us100": r"(?i:\bnasdaq\b(?!:| (?:minimum|notif|notice|list|delist|deficien|complian))"
        r"|\btech(?:nology)? stocks\b|\bmagnificent seven\b)"
        r"|\bNDX\b|\bNQ\b",
        "us500": r"(?i:\bS&P ?500\b|\bwall street\b(?! journal)|\bstock futures\b|\bdow jones\b"
        r"(?! newswires))|\bSPX\b|(?:U\.S\.|\bUS)(?i: (?:stocks?|equit(?:y|ies)|shares)\b)",
        "us30": r"(?i:\bdow jones\b(?! newswires))|\bDow\b|\bDJIA\b",
        "fed": r"\bFed\b|\bFOMC\b|(?i:\bfederal reserve\b)",
        "us_data": r"(?i:\bnon-?farm\b|\bpayrolls\b|\bjobless claims\b)|\bNFP\b|\bPCE\b"
        rf"|{US}(?i:.{{0,25}}\b(?:CPI|PPI|GDP|inflation|jobs|retail sales)\b)",
        "yields": r"(?i:\btreasur(?:y|ies|ys)\b(?! secretary| department)"
        r"|\b10[- ]year (?:yield|note)|\bbond yields?\b)",
        "USD": r"(?i:\bgreenback\b|\bdollar(?:'s|’s)?\b(?! (?:tree|general|store)))|\bUSDX?\b"
        r"|\bDXY\b",
        "EUR": r"(?i:\beuro(?:'s|’s)?\b(?! ?(?:\d|nccap|cup|league|banknote|coin))|\beuro ?zone\b"
        r"|\beuro area\b|\beuropean central bank\b)|\bECB\b|\bEUR\b|\bLagarde\b",
        "GBP": r"(?i:\bsterling\b|\bpound\b|\bbank of england\b|\bgilts?\b)|\bGBP\b|\bB[Oo]E\b",
        "JPY": r"(?i:\byen\b|\bbank of japan\b)|\bJPY\b|\bBo[Jj]\b|\bBOJ\b|\bUeda\b",
        "CHF": r"(?i:\bfranc\b|\bswiss national bank\b)|\bCHF\b|\bSNB\b",
        "AUD": r"(?i:\baustralian dollar\b|\breserve bank of australia\b)|\bAussie\b|\bAUD\b"
        r"|\bRBA\b",
        "NZD": r"(?i:\bnew zealand dollar\b|\breserve bank of new zealand\b)|\bKiwi\b|\bNZD\b"
        r"|\bRBNZ\b",
        "CNH": r"(?i:\b(?:yuan|renminbi)\b|\bpeople's bank of china\b)|\bCN[HY]\b|\bPBOC\b",
        "SEK": r"(?i:\bswedish kron(?:a|or)\b|\briksbank\b)|\bSEK\b",
        "NOK": r"(?i:\bnorwegian kron(?:e|er)\b|\bnorges bank\b)|\bNOK\b",
        "DKK": r"(?i:\bdanish kron(?:e|er)\b)|\bDKK\b",
        "SGD": r"(?i:\bsingapore dollar\b|\bmonetary authority of singapore\b)|\bSGD\b",
        "HKD": r"(?i:\bhong kong dollar\b)|\bHKD\b|\bHKMA\b",
        "MXN": r"(?i:\bmexican peso\b|\bbanxico\b)|\bMXN\b",
        "ZAR": r"(?i:\bsouth african? (?:reserve bank|rand)\b)|\bZAR\b|\bRand\b(?! paul| corp)",
        "TRY": r"(?i:\bturkish lira\b|\blira\b)",
        "PLN": r"(?i:\bzloty\b|\bnational bank of poland\b)|\bPLN\b",
        "CZK": r"(?i:\bczech (?:koruna|crown|national bank)\b)|\bCZK\b",
        "HUF": r"(?i:\bforint\b)|\bHUF\b",
        "THB": r"(?i:\bbaht\b|\bbank of thailand\b)|\bTHB\b",
        "CAD": r"(?i:\bcanadian dollar\b|\bloonie\b|\bbank of canada\b)|\bCAD\b|\bBoC\b",
    }.items()
}

CRYPTO = re.compile(
    r"(?i:\b(?:bitcoins?|ethereum|crypto\w*|stablecoins?|blockchains?|altcoins?|memecoins?|dogecoin"
    r"|solana|cardano|litecoin|ripple|tether|coinbase|binance|defi|web3|tokeni[sz](?:ed|ation))\b)"
    r"|\b(?:BTC|ETH|XRP|SOL|BNB|NFTs?)\b|\bEther\b"
)
CRYPTO_QUERY = '"Bitcoin" OR "Ethereum" OR "crypto market" OR "stablecoin" OR "XRP" OR "Solana"'

# How much a topic says about an instrument.
WEIGHTS = {
    "GOLD": {"gold": 1, "fed": 0.5, "us_data": 0.5},
    "SILVER": {"silver": 1},
    "BRENT": {"oil": 1},
    "WTI": {"oil": 1},
    "XNGUSD": {"gas": 1},
    "US100": {"us100": 1, "us500": 0.7, "fed": 0.5},
    "US500": {"us500": 1, "us100": 0.7, "fed": 0.6, "us_data": 0.6},
    "US30": {"us30": 1, "us500": 0.7, "fed": 0.5},
    "DXY": {"USD": 1, "fed": 0.8, "us_data": 0.8},
    "US10Y": {"yields": 1, "fed": 0.8, "us_data": 0.8},
}
# How the user is told what is looked for.
TOPIC_WORDS = {
    "GOLD": ("gold", "bullion", "XAU"),
    "SILVER": ("silver", "XAG"),
    "BRENT": ("oil", "crude", "Brent", "OPEC"),
    "WTI": ("oil", "crude", "WTI", "OPEC"),
    "XNGUSD": ("natural gas", "LNG", "Henry Hub"),
    "US100": ("Nasdaq", "tech stocks", "NDX"),
    "US500": ("S&P 500", "Wall Street", "US stocks"),
    "US30": ("Dow Jones", "DJIA"),
    "DXY": ("dollar", "greenback", "Federal Reserve"),
    "US10Y": ("Treasury yields", "10-year note", "Federal Reserve"),
}
# The bank itself: its own name says nothing, so only what it decides or says about rates counts.
OFFICIAL = {"fed": "fed", "ecb": "EUR", "boe": "GBP", "boj": "JPY", "snb": "CHF", "rba": "AUD"}
POLICY = re.compile(
    r"(?i)\bmonetary policy\b|\bpolicy rate\b|\bbank rate\b|\binterest rates?\b|\binflation\b"
    r"|\bFOMC\b"
    r"|\beconomic (?:outlook|activity|bulletin|projections)\b|\bbeige book\b|\bgovernor\b"
    r"|\bfinancial stability report\b|\boutlook for\b"
)
DECISIONS = re.compile(
    r"(?i)^monetary policy (?:decisions?|statement|assessment|summary)\b|\bissues FOMC statement\b"
    r"|^statement (?:on|by) .{0,60}\bmonetary policy\b|^bank rate \b"
    r"|^statement on monetary policy\b"
)
CURRENCIES = {name for name in TOPICS if name.isupper()}
# Only a flat list: Google finds nothing with brackets inside brackets.
QUERIES = {
    "GOLD": '"gold price" OR "gold prices" OR XAUUSD OR bullion',
    "SILVER": '"silver price" OR "silver prices" OR XAGUSD',
    "BRENT": '"Brent crude" OR "oil prices" OR OPEC',
    "WTI": '"WTI crude" OR "US crude" OR "crude inventories"',
    "XNGUSD": '"natural gas prices" OR "natural gas futures" OR "Henry Hub"',
    "US100": '"Nasdaq 100" OR "Nasdaq futures"',
    "US500": '"S&P 500" OR "stock futures"',
    "DXY": '"dollar index" OR "US dollar" OR greenback',
    "US10Y": '"Treasury yields" OR "10-year yield" OR "Federal Reserve"',
}
BANKS = {
    "EUR": "ECB",
    "GBP": '"Bank of England"',
    "JPY": '"Bank of Japan"',
    "CHF": '"Swiss National Bank"',
    "AUD": '"Reserve Bank of Australia"',
    "NZD": "RBNZ",
    "CAD": '"Bank of Canada"',
}

URGENT = re.compile(
    r"(?i:\bbreaking\b|\brate (?:decision|hike|cut)s?\b.{0,40}\b(?:announce|surprise|emergency)"
    r"|\bnon-?farm payrolls\b|\bcurrency intervention\b|\bemergency (?:meeting|rate)\b"
    r"|\b(?:raises?|cuts?|hikes?|lowers?|holds?|keeps?|leaves?)\b.{0,30}\b(?:interest|policy|key"
    r"|benchmark|cash)? ?rates?\b.{0,40}\b(?:basis points?|bps?|percent|steady|unchanged|%)"
    r"|\bissues FOMC statement\b|\bmonetary policy decisions?\b)"
    r"|(?i:\binflation\b.{0,60}\b(?:rises?|rose|falls?|fell|eases?|eased|slows?|slowed|cools?|cooled"
    r"|jumps?|jumped|accelerates?|accelerated|hits?)\b.{0,30}\d)"
    r"|\b(?:CPI|NFP|PCE)\b.{0,60}(?:\d|\b(?:rises?|falls?|rose|fell|beats?|misses|above|below)\b)"
)
# What may happen is not news yet, and mortgages are not central banks.
NOT_URGENT = re.compile(
    r"(?i)\?|\b(?:preview|ahead of|what to expect|expected to|forecasts?|could|may|might|will|if"
    r"|should|week ahead|mortgage|analysis|outlook|bets?|minutes)\b"
)
JUNK = re.compile(
    r"(?i)\b(?:gold|silver) (?:rate|price)s? today\b|\bcurrent price of (?:gold|silver)\b"
    r"|\b(?:18|22|24)[- ]?(?:k|kt|ct|carats?|karats?)\b|\bgold rates? in\b|\bbullion rates\b"
    r"|\bper (?:10 ?)?(?:grams?|tola|bhari)\b|\b(?:rs\.?|tk) ?\d|₹|\bchart image by\b"
    r"|\bprediction market$"
)


@dataclass(frozen=True)
class Known:
    """An instrument, as far as news is concerned."""

    id: int
    symbol: str
    name: str
    asset_class: str
    news_names: tuple[str, ...] = ()  # names that the user added

    @property
    def us_ticker(self) -> str | None:
        """At an American stock exchange, for sources that have news by company."""
        _, _, exchange = self.symbol.partition(".")
        american = exchange.removesuffix("-24") in ("", "NAS", "NYSE", "US")
        return self.names.ticker if american and self.asset_class in ("stock", "fund") else None

    @property
    def names(self) -> Names:
        return _names(self.symbol, self.name, self.asset_class)

    @property
    def rules(self) -> str:
        """The instrument whose rules it has: GOLD for XAUJPY, and else itself."""
        return self.symbol if self.symbol in WEIGHTS else self.names.same_as or self.symbol

    @property
    def currencies(self) -> tuple[str, str] | None:
        symbol = news_names.root(self.symbol)
        pair = symbol[:3], symbol[3:6]
        return pair if self.asset_class == "fx" and set(pair) <= CURRENCIES else None

    @property
    def pattern(self) -> re.Pattern | None:
        return _pattern(self.names, tuple(self.news_names))

    @property
    def found_by(self) -> list[str]:
        """The names that are looked for, to show to the user."""
        if words := TOPIC_WORDS.get(self.rules):
            return list(words)
        if pair := self.currencies:
            return [f"{pair[0]}/{pair[1]}", *(BANKS[c].strip('"') for c in pair if c in BANKS)]
        names = self.names
        doubtful = [f"{word} stock" for word in names.doubtful]
        return [*names.words, *names.exact, *doubtful, *([names.ticker] if doubtful else [])]


_names = cache(news_names.names_of)
_pattern = cache(news_names.pattern)


def google_query(instrument: Known) -> str:
    """Nothing when no newspaper would write about it."""
    own = [f'"{name}"' for name in instrument.news_names]
    if (query := QUERIES.get(instrument.rules)) is not None:
        return " OR ".join([query, *own])
    if (pair := instrument.currencies) is not None:
        first, second = pair
        banks = [BANKS[c] for c in pair if c in BANKS][:1]
        return " OR ".join([f'"{first}/{second}"', first + second, *banks, *own])
    names = instrument.names
    if instrument.asset_class in ("stock", "fund"):
        # The best known name is the shortest: Meta, and not Meta Platforms.
        best = min(names.words or names.doubtful or (instrument.name,), key=len)
        return " OR ".join([f'"{best} stock"', f'"{best} shares"', *own])
    return " OR ".join([*(f'"{word}"' for word in names.words[:3]), *own])


def _strength(pattern: re.Pattern, title: str, text: str) -> float:
    if pattern.search(title):
        return 1.0
    found = sum(1 for _ in zip(pattern.finditer(text), range(OFTEN), strict=False))
    return OFTEN_IN_TEXT if found >= OFTEN else IN_TEXT if found else 0.0


def tag(
    title: str,
    body: str | None,
    tickers: set[str],
    instruments: list[Known],
    source: str = "",
    crypto: bool = False,
) -> dict[int, float]:
    """The instruments that the item is about, with how much: from 0.5 to 1."""
    text = body or ""
    # "Australian dollar" says nothing about the US one.
    alone = PAIRS.sub(" ", title), PAIRS.sub(" ", text)
    dollar = OTHER_DOLLARS.sub(" ", alone[0]), OTHER_DOLLARS.sub(" ", alone[1])
    topics = {
        name: _strength(
            pattern, *(dollar if name == "USD" else alone if name in CURRENCIES else (title, text))
        )
        for name, pattern in TOPICS.items()
    }
    if (bank := OFFICIAL.get(source)) is not None:
        topics[bank] = float(bool(POLICY.search(title)))
    found = {}
    for i in instruments:
        if (weights := WEIGHTS.get(i.rules)) is not None:
            relevance = max(topics[topic] * weight for topic, weight in weights.items())
        elif (pair := i.currencies) is not None:
            relevance = _pair(i, pair, title, text, topics)
        else:
            # Coins have names such as Stellar and Dash, which mean something else in other news.
            relevance = (
                _named(i, title, text, tickers) if crypto or i.asset_class != "crypto" else 0
            )
        if i.news_names:  # they count for every kind of instrument
            relevance = max(relevance, _strength(_pattern(Names(), i.news_names), title, text))
        if relevance >= ENOUGH:
            found[i.id] = round(relevance, 2)
    return found


def _pair(
    i: Known, pair: tuple[str, str], title: str, text: str, topics: dict[str, float]
) -> float:
    first, second = pair
    both = _strength(re.compile(rf"(?i)\b{first} ?[/-]? ?{second}\b"), title, text)
    a, b = topics[first], topics[second]
    if min(a, b) > 0:
        both = max(both, 0.9 * min(a, b), 0.6 * max(a, b))
    if "USD" in pair:  # news about the yen is about USDJPY, but news about the dollar is about DXY
        return max(both, 0.7 * (b if first == "USD" else a))
    return max(both, 0.5 * max(a, b))


def names_it(i: Known, title: str, text: str | None) -> bool:
    """For sources that say which company they mean, where any of its names is enough."""
    words = [*i.names.words, *i.names.doubtful, *i.news_names, i.names.ticker]
    found = "|".join(re.escape(word) for word in words if word)
    return bool(re.search(rf"(?i)(?<!\w)(?:{found})(?!\w)", f"{title}\n{text or ''}"))


def _named(i: Known, title: str, text: str, tickers: set[str]) -> float:
    if i.names.ticker and i.names.ticker in tickers and i.asset_class != "crypto":
        return 1.0
    if (pattern := i.pattern) is None:
        return 0
    return _strength(pattern, title.replace("’", "'"), text.replace("’", "'"))


def is_crypto(title: str, body: str | None) -> bool:
    return _strength(CRYPTO, title, body or "") >= ENOUGH


def is_urgent(title: str, source: str = "") -> bool:
    if source in OFFICIAL:
        return bool(DECISIONS.search(title))
    return bool(URGENT.search(title)) and not NOT_URGENT.search(title)


def is_junk(title: str) -> bool:
    """Price lists of jewellers and betting pages, which search results are full of."""
    return bool(JUNK.search(title))
