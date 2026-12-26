"""What newspapers call an instrument.

A broker writes "Alphabet Inc C  24/5 CFD", "WTI_H7" or "1000xSHIB", and a newspaper "Google",
"oil" or "Shiba Inu". The rules were tried on all 8,144 instruments of IC Markets.
"""

import re
from dataclasses import dataclass

# Funds that only follow something that is known here already.
FUNDS = {
    "SPY": "US500", "VOO": "US500", "IVV": "US500", "QQQ": "US100", "TQQQ": "US100",
    "DIA": "US30", "GLD": "GOLD", "IAU": "GOLD", "SLV": "SILVER", "USO": "WTI", "BNO": "BRENT",
    "UNG": "XNGUSD", "TLT": "US10Y", "IEF": "US10Y", "UUP": "DXY",
}  # fmt: skip
SAME = {"USTEC": "US100", "DX": "DXY", "UST02Y": "US10Y", "UST05Y": "US10Y", "UST30Y": "US10Y"}
SAME |= {"UST10Y": "US10Y"}
# Indices, bonds and goods with a name that nobody writes. The first one is the best known.
KNOWN = {
    "DE40": ("DAX",),
    "MIDDE50": ("MDAX",),
    "TECDE30": ("TecDAX",),
    "UK100": ("FTSE 100", "FTSE"),
    "F40": ("CAC 40",),
    "STOXX50": ("Stoxx 50", "European stocks", "European shares"),
    "ES35": ("IBEX 35", "IBEX"),
    "IT40": ("FTSE MIB",),
    "NETH25": ("AEX index",),
    "SWI20": ("Swiss Market Index", "Swiss stocks"),
    "NOR25": ("OBX index", "Oslo Bors"),
    "SE30": ("OMX Stockholm", "OMXS30"),
    "SA40": ("JSE Top 40", "South African stocks"),
    "CA60": ("TSX",),
    "JP225": ("Nikkei", "Japanese stocks"),
    "HK50": ("Hang Seng", "Hong Kong stocks"),
    "CHINAH": ("Hang Seng China Enterprises", "Hong Kong stocks"),
    "CHINA50": ("China A50", "Chinese stocks", "China stocks", "CSI 300"),
    "AUS200": ("ASX 200", "ASX", "Australian shares"),
    "US2000": ("Russell 2000", "small caps", "small-cap stocks"),
    "VIX": ("VIX", "volatility index"),
    "EURBND": ("Bund", "Bunds", "German bonds"),
    "EURBBL": ("Bobl", "Bund", "Bunds"),
    "EURSCA": ("Schatz", "Bund", "Bunds"),
    "ITB10Y": ("BTP", "BTPs", "Italian bonds"),
    "JGB10Y": ("JGB", "JGBs", "Japanese government bonds"),
    "COFFEE": ("coffee prices", "coffee futures", "arabica", "robusta"),
    "SUGAR": ("sugar prices", "sugar futures", "raw sugar"),
    "COCOA": ("cocoa",),
    "UKCOCOA": ("cocoa",),
    "COTTON": ("cotton prices", "cotton futures"),
    "CORN": ("corn prices", "corn futures", "corn exports"),
    "WHEAT": ("wheat prices", "wheat futures", "wheat exports"),
    "SBEAN": ("soybeans", "soybean"),
    "OJ": ("orange juice",),
}
# What a company is also called.
NICKNAMES = {
    "alphabet": ("Google",),
    "meta platforms": ("Meta", "Facebook"),
    "strategy": ("MicroStrategy",),
    "taiwan semiconductor": ("TSMC",),
    "advanced micro devices": ("AMD",),
    "international business machines": ("IBM",),
    "berkshire hathaway": ("Berkshire", "Warren Buffett"),
    "johnson & johnson": ("J&J",),
    "procter & gamble": ("P&G",),
    "walt disney": ("Disney",),
    "coca-cola": ("Coke",),
    "goldman sachs": ("Goldman",),
    "jpmorgan chase": ("JPMorgan", "JP Morgan"),
    "bank of america": ("BofA",),
    "exxon mobil": ("Exxon", "ExxonMobil"),
    "chevron": (),
    "general motors": ("GM",),
    "general electric": ("GE Aerospace",),
    "hewlett packard enterprise": ("HPE",),
    "eli lilly": ("Lilly",),
    "eli lilly & co": ("Eli Lilly", "Lilly"),
    "novo nordisk": ("Novo",),
    "super micro computer": ("Supermicro", "Super Micro"),
    "space exploration technologies": ("SpaceX",),
    "bayerische motoren werke": ("BMW",),
    "lvmh moet hennessy louis vuitton": ("LVMH",),
    "sap": (),
    "asml holding": ("ASML",),
    "arm holdings": ("Arm Holdings",),
    "wells fargo & co": ("Wells Fargo",),
    "merck & co": ("Merck",),
    "deere & co": ("Deere", "John Deere"),
    "rio tinto": (),
    "raytheon technologies": ("RTX", "Raytheon"),
    "rtx": ("Raytheon",),
    "lockheed martin": ("Lockheed",),
    "trump media & technology group": ("Trump Media", "Truth Social"),
    "gamestop": (),
    "coinbase global": ("Coinbase",),
    "robinhood markets": ("Robinhood",),
    "unitedhealth": ("UnitedHealth",),
}  # fmt: skip

_LEGAL = (
    r"inc|corp|corporation|incorporated|company|co|cos|plc|ltd|limited|llc|lp|sab|n\.?v|s\.?a|a\.?g"
    r"|s\.?e|s\.?p\.?a|oyj|abp|asa|a/s|ab|as|kgaa|pjsc|psc|sca|saca|cv|hf|sa/nv|bancorp|adr|reit|etf"
    r"|etn|trust|groupe?|holdings?|mfg"
)
_END = re.compile(rf"(?i)[\s,.&-]+(?:{_LEGAL})\.?$")
_NOISE = re.compile(
    r"(?i)\bCFD\b|\b24/5\b|\([^)]*\)|/\s?[A-Z]{2,}\b(?<!/NV)(?<!/S)|\bvs\b.*$|\bcommon stock\b"
    r"|-\s?(?:cl(?:ass)? ?)?[a-c]\b(?=\s|$)|-?\s?(?:ny )?reg shr\b|-?\s?spon(?:sored)?\b.*"
    r"|\s-\s?[a-z]+ shares\b|\bclass [a-c]\b|\bregistered shares\b"
)
_SHARE_CLASS = re.compile(r"(?<=\w)\s+-?\s*[A-C]$")
_GENERAL = re.compile(
    r"(?i)[\s-]+(?:platforms|technologies|technology|motors?|systems|pharmaceuticals?|therapeutics"
    r"|international|industries|global|markets|energy|resources|financial|laboratories|labs"
    r"|communications|entertainment|networks?|software|brands|worldwide|biosciences|sciences"
    r"|airlines|semiconductor|computer|interactive|solutions|services|enterprises|stores"
    r"|wholesale|mobility|automotive|aerospace|semiconductors)$"
)
# Words that say nothing alone, because they are also written about anything else. Many are company
# names that were also in small letters in half a million words of stored news.
ORDINARY = frozenset(
    """
    "" advanced advantage affirm africa agility air alarm align alliance allied alpha aluminum
    american amicus anchor angel animal ant applied apr arch ares arm arrow artist asia aspen
    athlete atlantic atlas aug aurora australia autumn avenue aware axis baker bakery balance ball
    bamboo band bandwidth bank banner barber basic bay beach beam bear beauty bell benefit best
    beta beyond big bill bird birth bishop black blade blaze blend block bloom blossom blue board
    boat body bolt bond booking boot border boss bottle bounce box boxed brave brazil bread breeze
    brick bridge bridges bright brilliant british broad brook brown brush buffalo build bull
    bullish bunker burlington business butter cable cactus california camp canada canadian canal
    candle candy canvas capital captain cardinal care cargo carnival carrier cars carter cascades
    case cash castle cat cedar center central centre century certain chain champion change channel
    chapter chart charter chase cheer chief chile china choice church circle circuit citizens city
    civil class classic clean clear climate climb clock cloud club coal coast coastal cobra cocoa
    code coffee coherent coin collective college columbia combat comfort command commerce common
    community compact compass complete compound computers computing concentrix concrete connect
    conquest constellation consumer control cooper copa copper coral core corn corner corporate
    cosmos cotton council country courage cover craft crane cream creative credit crest criteria
    cross crown crystal culture curve custom customers cycle daily data dave dawn day dec decision
    deep defense delta demand design desk destination deutsche diamond diana digit digital direct
    discover discovery diversified diversity do doctor dog dollar dolphin domain dominion door
    double dow draft dragon dream drive driven drone dry duke dynamic eagle earth east eastern
    eastman easy ecb eco edge edison education electric element elite elliptic embrace emerald
    emerge empire employers endeavor energizer energy engine enterprise entrepreneur envoy equinox
    equity era escape essential establishment estate eternal euro europe european event ever
    everest evergreen evolution exact excel exchange expand expert explorer exponent express
    extend extra extreme eye fabric factor fair faith falcon family farm fashion fast fate fathom
    feather feb fed federal fiber fidelity field figure final finance financial find fine finish
    fire first fish fit five flag flare flash fleet flex florida flow flower fluent fluid flux fly
    focus folk food force ford forest forge formula fortune forum forward fossil foster foundation
    fountain fox frame france franklin free freedom fresh friday friend frontier fruit fuel full
    fund funko fusion future gain gala galaxy game gap garden gate gateway gather gear gen gene
    general genesis genius gentle german germany glacier glass global glory go goal gold golden
    good grab grace grade grain grand granite graph graphic grass gravity great greece green grid
    grocery ground group grove growth guardian guess guide gulf hallmark hammer hand happen happy
    harbor hard hardware harmony harvest haven hawk health healthcare heart heat heavy height
    helix hello heritage hero high hill history hold home honest honey hong hope horizon horse
    host hotel hour house hub human hunt hunter hut hydro ice icon ideal image imagine immune
    immutable impact income independence independent index india indian industrial infinity
    information innovative insight inspire inspired instant institute insurance intact integrated
    inter interest interface interior international invest investor iris iron island israel italy
    ivory jack jaguar jan japan jet jewel join joint journal journey joy judge juice jul jump jun
    junction jungle junior just justice keen keep key kid kind kinetic king kiosk knight knot
    korea label labor ladder lake lamb land landmark lands lane lantern large laser last latitude
    lattice launch laurel law lead leader leaf league lee legacy legend lemon lending lens leopard
    level lever liberty license life lifetime lift light limit limited line lineage link lion
    liquid liquidity list lithium little live lng loan local lodge logic london long look loop
    loyalty lucid lucky luna lush luxury lynx machine madison magic magnet magnolia main major
    maker man manchester manitou maple mar marathon marine mark marker market martin master match
    matrix maverick max maze mechanics medal media medicine medium mega member mercury mercy merit
    mesa message metal meter method metro mexico micro mid middle mile military milk mill mind
    mine mini mint mirror mission mister mobile mode model modern moment momentum monarch monday
    money monitor monster mood moon moral more morning motion motor motorcar mountain move
    movement mr murphy music mutual mystic nasdaq national native natural nature navigator near
    nerve net network neutral new news next nice night noble nomad nordic norm north northern
    norway norwegian note nov nova novel now number nurse oak oasis obsidian ocean oct offer
    office official oil oil&gas old olive olympic omega omni on one onward opal opec open opera
    optical optimal optimism optimum option oracle orange orbit orchard orchid order organic
    origin original outdoor outfront outlook outset owl own oxygen pace pacific packaging page
    paint palace palm panel panther paper par parade paragon parent park partner parts passage
    path patriot pattern pay payment peace peach peak pearl penguin penny people perfect
    performance perimeter permanent person perspective pet petrol phoenix phone photo physical
    piano picture piece pilot pine pinnacle pioneer pipe pitch pizza place plain plan planet
    planned plant plasma plastic platform platinum play player plaza plug plus point poland polar
    pole policy polished pony pool popular porch port portal portfolio position post potential
    powder power prairie precious precision premier premium prepaid present prestige price pride
    primary prime principal print priority private prize pro process produce product professional
    profit program progress progressive project promise proof propel property prosper protect
    provident public pure purple purpose puzzle pyramid quality quant quantum quarter queen quest
    quick quiet radiant radio rail rain rainbow ranch random range rapid rare rate raven reach
    reading ready real reality reason rebel receipt recipe reconnaissance record recruit red reed
    refuge regal region regional regions regular relay reliance remedy renaissance render renew
    renewable repay republic research reserve residential resolute resource response rest retail
    return revelation review revolution revolve rhythm rice rich ride ridge right ring rise river
    road robot rock rocket rocky role roof room root rose ross rough round route rover royal ruby
    rule rush s&p saba sable safe saga sage sail salon salt sand sandler sapphire satellite sats
    save scale scene scholar school science score scout screen script sea seal search season
    second secure security seed sei select sempra senior sense sentinel sept series service
    services seven shade shadow shape share shark sharp shield shift shine ship shoe shop shore
    short show side sight sign signal signature silence silicon silk silver simon simple simply
    singapore single sister site skill skin sky skyline sleep slide slim small smart smile smith
    smoke snap snow social society soft software solana solar sole solid solo solution song sonic
    soul sound source south southern southwest space spain spark speak special spectrum speed
    sphere spin spirit split sport spot spread spring sprout spx squad square stable stacks
    stadium staff stage stamp stand standard star state steam steel stem step sterling stock stoke
    stone storage storm story strata strategic strategy stream street stride strike string strive
    strong structure student studio style sugar sui suite summer summit sun sunday sunrise sunset
    super supply support supreme surf surface surge survey sustain swan sweden sweet swift swiss
    switch switzerland symbol synergy system table tactical tag tailor taiwan take talent talk
    talon tank tap tape target task taste tax tea teacher team technical tele tempest temple ten
    term terminal terra test texas text textile the theater theory thermal thunder tide tiger tile
    tim time tiny tip titan title toast tobacco today together token tomorrow tool top torch
    torrent tortoise total touch tour tower town toy track traction trade tradition trail train
    trans transact transfer transform transit transport travel travelers treasure treasury treaty
    tree trend tri trial tribe tribune trigger trinity trip tron tropical truck true trump trust
    tuesday turkey turn turner turtle twin twist tyler ultra umbrella uniform union unique unit
    united unity universal universe up upland upper upside uranium urban us utility v vacation
    valley value vault vector vehicle velocity velvet venture venus vera verge verse version
    vertex vertical vessel veteran viable victor victory video view viking village vine vintage
    vinyl viper virgin virtual virtue virtuoso virus visa visible vision visitor visual vital
    vocal voice void volt volume vote voyage voyager wag walk walker wall war warehouse warrior
    washington waste watch water waters wave wealth weather web week west western whale wheat
    wheel wheels whistle white whole wide wild williams willow win wind window wine wing winner
    winter wire wisdom wise wish wolf wonder wood word work workday workhorse world worldcoin
    worth wrap xp xrp yellow yield york young youth zebra zenith zero zone zoom
    111 amc amplify archer array bancorp beijing buckle catalyst cipher cypherpunk denali eve hudson
    immersion imperial intrusion jackson merchants minerals nb novo opportunity pennant prudential
    q2 robin rogers stellar th troops vantage
    """.split()
) | {
    "natural gas", "national bank", "financial institutions", "service corp",
    "new jersey", "helios", "nexgen", "mccormick", "emirates", "qt", "pra", "dbv",
    "quantum computing", "turning point", "semiconductor manufacturing", "global payments",
}  # fmt: skip
# These mean something else even with "stock" or "earnings" beside them: "the next earnings".
NEVER = frozenset(
    "us next nasdaq gold silver oil tech bank penny dividend growth value global energy".split()
)

# Before "stock" and "shares" these are words, and not the ticker of a company.
NOT_TICKERS = ORDINARY | frozenset(
    "ai it us uk eu ev etf ipo ceo tv pc hk un uae hp all any are bad big buy can cut for has hot"
    " its low my no old our own red so top two was why you usd eur gbp jpy btc eth ltc sol ens wti"
    " asx lse jd".split()
)
AMERICAN = ("", "NAS", "NYSE", "US")
# As in "NASDAQ: NVDA". Anything else before the colon can be the start of a sentence.
EXCHANGE = r"\b(?i:nasdaq(?:gs|gm|cm)?|nyse(?: ?american| ?arca)?|amex|cboe|bats|otc\w*)"


@dataclass(frozen=True)
class Names:
    same_as: str | None = None  # an instrument with rules of its own, such as GOLD
    words: tuple[str, ...] = ()  # each of them is enough
    exact: tuple[str, ...] = ()  # in just these capitals
    doubtful: tuple[str, ...] = ()  # only with "stock", "shares" and the like beside them
    ticker: str = ""  # at a stock exchange, or the short name of a coin


def root(symbol: str) -> str:
    """WTI_H7 is WTI, NVDA.NAS-24 is NVDA and BRK-B.NYSE is BRK-B."""
    symbol = re.sub(r"_CFD$|\.[^.]*$|_[A-Z]\d+$|-24_7$", "", re.sub(r"_CFD$", "", symbol))
    return re.sub(r"^1000x", "", symbol)


def names_of(symbol: str, name: str, asset_class: str) -> Names:
    short = root(symbol)
    key = SAME.get(short.upper(), short.upper())
    if asset_class in ("metal", "energy"):
        first = name.casefold()
        for word, same in (
            ("gold", "GOLD"),
            ("silver", "SILVER"),
            ("brent", "BRENT"),
            ("crude", "WTI"),
            ("natural gas", "XNGUSD"),
        ):
            if word in first:
                return Names(same)
        return Names(words=(re.sub(r"\s*(?:\bvs\b|futures).*", "", name, flags=re.I),))
    if asset_class == "fund" and key in FUNDS:
        return Names(FUNDS[key], ticker=key)
    if asset_class not in ("stock", "fund", "crypto"):
        if words := KNOWN.get(key):
            return Names(words=words)
        if asset_class in ("index", "rate", "other", "fx"):
            return Names(key)
    if asset_class == "crypto":
        return _coin(short, name)
    if key in FUNDS and re.search(r"(?i)\bETF\b|trust|shares|fund", name):
        return Names(FUNDS[key], ticker=key)
    exchange = symbol.partition(".")[2].removesuffix("-24")
    return _company(short, name, american=exchange in AMERICAN)


def _coin(short: str, name: str) -> Names:
    ticker = short.removesuffix("USD").upper()
    spoken = re.sub(r"(?i)\s*(?:\(.*?\)|\bvs\b.*|\btoken\b|\bprotocol\b|\bnetwork\b)", "", name)
    spoken = {"XLM": "Stellar", "XRP": "Ripple", "ETH": "Ethereum"}.get(ticker, spoken.strip())
    words = [spoken] if spoken.casefold() not in ORDINARY else []
    if ticker == "ETH":
        words.append("Ether")
    # Shorter ones are words, such as OP and IP.
    exact = (ticker,) if len(ticker) >= 3 and ticker != "ACT" else ()
    return Names(words=_unique([w for w in words if w != ticker]), exact=exact, ticker=ticker)


def _company(short: str, name: str, *, american: bool) -> Names:
    """The same ticker is another company at another exchange, and newspapers mean the US one."""
    full = _SHARE_CLASS.sub("", re.sub(r"\s+", " ", _NOISE.sub(" ", name)).strip(" -,."))
    found = [NICKNAMES.get(full.casefold())]
    while (shorter := _END.sub("", full)) != full and shorter:
        full = shorter
        found.append(NICKNAMES.get(full.casefold()))
    words = [full]
    brief = full
    fund = re.search(r"(?i)\b(?:ETF|ETN|SPDR|iShares|ishrs|Invesco|Vanguard|ProShares)\b", name)
    while not fund and (shorter := _GENERAL.sub("", brief)) != brief and shorter:
        brief = shorter
        found.append(NICKNAMES.get(brief.casefold()))
    if brief != full and brief.split()[-1].casefold() not in ("of", "and", "the", "&"):
        words.append(brief)
    words += [re.sub(r"(?i)\.com$", "", w) for w in words if w.casefold().endswith(".com")]
    words += [n for nicknames in found if nicknames for n in nicknames]
    ordinary = full.casefold() in ORDINARY
    return Names(
        words=tuple(w for w in _unique(words) if len(w) > 1 and w.casefold() not in ORDINARY),
        doubtful=(full,) if ordinary and full.casefold() not in NEVER else (),
        ticker=short.upper().replace("-", ".") if american else "",
    )


def _unique(words: list[str]) -> tuple[str, ...]:
    return tuple({w.casefold(): w for w in reversed(words) if w}.values())[::-1]


def pattern(names: Names, own: tuple[str, ...] = ()) -> re.Pattern | None:
    """Finds the names in a headline. `own` are those that the user added."""
    parts = [_whole(word) for word in names.exact]
    for word in names.words:
        # A broker writes NVIDIA or GITLAB, and a newspaper Nvidia and GitLab. But the first letter
        # has to be a capital one, because an apple is a fruit.
        if not word[0].isupper():
            parts.append(f"(?i:{_whole(word)})")
        elif len(word) <= 4:
            parts += [_whole(w) for w in {word, word.upper(), word.title()}]
        else:
            parts.append(rf"(?<![\w&]){word[0]}(?i:{re.escape(word[1:])})(?![\w&])")
    for word in own:
        parts.append(_whole(word) if word.isupper() else f"(?i:{_whole(word)})")
    about = r"(?:'s)? (?i:stock|shares?|earnings|CEO|inc\b|corp\b|co\b|plc\b|investors)"
    parts += [_whole(w) + about for w in names.doubtful]
    if names.ticker:
        t = re.escape(names.ticker)
        parts += [rf"\${t}\b(?!-)", rf"{EXCHANGE}: ?{t}\b"]
        if len(names.ticker) >= 2 and names.ticker.casefold() not in NOT_TICKERS:
            parts += [rf"\({t}\)", rf"\b{t} (?i:stock|shares)\b"]
    return re.compile("|".join(parts)) if parts else None


def _whole(word: str) -> str:
    """The word, but not as a part of another one."""
    return rf"(?<![\w&.$]){re.escape(word)}(?![\w&])"  # and not in "C$10.3M"
