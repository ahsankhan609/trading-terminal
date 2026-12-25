"""The key figures of the Macro screen: where they come from, and what they tell."""

# The Urdu lines look longer to the checker than they are on screen.
# ruff: noqa: E501

from typing import Literal, NamedTuple

Group = Literal["rates", "inflation", "jobs", "growth", "stress", "money"]
# The figure itself, its change to a year before in percent, or its change to the one before.
Show = Literal["level", "year", "change"]


class Figure(NamedTuple):
    id: str
    name: str
    group: Group
    unit: str
    digits: int
    english: str
    urdu: str
    show: Show = "level"
    scale: float = 1  # what one of the source's units is in ours
    provider: str = "fred"
    revised: bool = False  # older values change later, so each version is kept
    mark: float | None = None  # a line worth showing in its chart


FIGURES = [
    # ------------------------------------------------------------------ interest rates
    Figure(
        "DFEDTARU",
        "Fed rate, upper end",
        "rates",
        "%",
        2,
        "The upper end of the range that the Fed sets. All other American rates start from it.",
        "یہ وہ شرح سود ہے جو Fed خود طے کرتا ہے (range کا اوپر والا سرا)۔ "
        "امریکہ کی باقی تمام شرحیں اسی سے شروع ہوتی ہیں۔",
    ),
    Figure(
        "DGS3MO",
        "US 3-month yield",
        "rates",
        "%",
        2,
        "What the government pays for three months. It stays close to the Fed's rate.",
        "حکومت تین مہینے کے قرض پر یہ سود دیتی ہے۔ یہ Fed کی شرح کے قریب رہتا ہے۔",
    ),
    Figure(
        "DGS2",
        "US 2-year yield",
        "rates",
        "%",
        2,
        "Shows what traders expect from the Fed in the next two years. A rise usually helps the"
        " dollar and weighs on gold.",
        "یہ بتاتا ہے کہ traders اگلے دو سال میں Fed سے کیا امید رکھتے ہیں۔ "
        "یہ بڑھے تو عام طور پر ڈالر مضبوط ہوتا ہے اور سونے پر دباؤ آتا ہے۔",
    ),
    Figure(
        "DGS10",
        "US 10-year yield",
        "rates",
        "%",
        2,
        "The most watched interest rate of the world. A fast rise weighs on shares, most of all"
        " on technology.",
        "دنیا میں سب سے زیادہ اسی شرح پر نظر رکھی جاتی ہے۔ "
        "یہ تیزی سے بڑھے تو shares پر دباؤ آتا ہے، خاص طور پر technology پر۔",
    ),
    Figure(
        "DGS30",
        "US 30-year yield",
        "rates",
        "%",
        2,
        "Shows trust in the long run: inflation, and how much debt the government makes.",
        "یہ لمبے عرصے کا بھروسہ دکھاتا ہے: مہنگائی کتنی ہوگی اور حکومت کتنا قرض لے گی۔",
    ),
    Figure(
        "DFII10",
        "10-year real yield",
        "rates",
        "%",
        2,
        "The 10-year yield after inflation. Gold pays no interest, so it usually suffers when"
        " this rises.",
        "مہنگائی نکالنے کے بعد 10 سال کا اصل سود۔ سونا کوئی سود نہیں دیتا، "
        "اس لیے یہ بڑھے تو عام طور پر سونا گرتا ہے۔",
    ),
    Figure(
        "T10YIE",
        "Expected inflation, 10 years",
        "rates",
        "%",
        2,
        "The inflation that bond traders expect on average for ten years. The Fed wants about 2%.",
        "Bond traders کے خیال میں اگلے دس سال اوسط مہنگائی اتنی رہے گی۔ Fed تقریباً 2% چاہتا ہے۔",
    ),
    Figure(
        "T10Y2Y",
        "Curve: 10 less 2 years",
        "rates",
        "%",
        2,
        "Below zero, short loans cost more than long ones. That came before most recessions, often"
        " a year or more earlier.",
        "یہ صفر سے نیچے ہو تو چھوٹا قرض لمبے قرض سے مہنگا ہوتا ہے۔ "
        "اکثر recessions سے پہلے ایسا ہوا، کئی بار ایک سال یا اس سے بھی پہلے۔",
        mark=0,
    ),
    Figure(
        "T10Y3M",
        "Curve: 10 years less 3 months",
        "rates",
        "%",
        2,
        "The same with the 3-month yield. The Fed's own economists use this one for the chance of"
        " a recession.",
        "وہی چیز، مگر 3 مہینے کی شرح کے ساتھ۔ Fed کے اپنے economists "
        "recession کا امکان اسی سے نکالتے ہیں۔",
        mark=0,
    ),
    Figure(
        "THREEFYTP10",
        "Term premium, 10 years",
        "rates",
        "%",
        2,
        "The extra yield that buyers want for holding a long bond. It rises when they worry about"
        " debt or inflation.",
        "لمبا bond رکھنے کے بدلے خریدار جو اضافی سود مانگتے ہیں۔ قرض یا مہنگائی کی فکر ہو تو یہ بڑھتا ہے۔",
    ),
    Figure(
        "DTWEXBGS",
        "Dollar, broad index",
        "rates",
        "",
        1,
        "The dollar against the currencies of all big trading partners, not only the six of DXY.",
        "ڈالر کی قیمت تمام بڑے تجارتی ملکوں کی کرنسیوں کے مقابلے میں، صرف DXY والی چھ کے نہیں۔",
    ),
    # ---------------------------------------------------------------------- inflation
    Figure(
        "CPIAUCNS",
        "CPI, year on year",
        "inflation",
        "%",
        1,
        "How much more expensive life is than a year ago.",
        "ایک سال پہلے کے مقابلے میں زندگی کتنی مہنگی ہوئی۔",
        "year",
        revised=True,
    ),
    Figure(
        "CPILFENS",
        "Core CPI, year on year",
        "inflation",
        "%",
        1,
        "The same without food and energy, which jump up and down. It shows the trend better.",
        "وہی چیز خوراک اور توانائی کے بغیر، کیونکہ وہ بہت اوپر نیچے ہوتی ہیں۔ اس سے اصل رخ بہتر نظر آتا ہے۔",
        "year",
        revised=True,
    ),
    Figure(
        "PCEPI",
        "PCE, year on year",
        "inflation",
        "%",
        1,
        "The Fed's own measure of inflation. Its goal of 2% is about this one.",
        "مہنگائی ناپنے کا Fed کا اپنا پیمانہ۔ 2% کا ہدف اسی کے لیے ہے۔",
        "year",
        revised=True,
        mark=2,
    ),
    Figure(
        "PCEPILFE",
        "Core PCE, year on year",
        "inflation",
        "%",
        1,
        "The inflation figure that the Fed looks at most. Above 2% it has a reason to keep rates"
        " high.",
        "مہنگائی کا وہ عدد جسے Fed سب سے زیادہ دیکھتا ہے۔ "
        "یہ 2% سے اوپر ہو تو Fed کے پاس شرح سود اونچی رکھنے کی وجہ ہوتی ہے۔",
        "year",
        revised=True,
        mark=2,
    ),
    Figure(
        "PPIFIS",
        "Producer prices, year on year",
        "inflation",
        "%",
        1,
        "What companies pay each other. It can reach the shops some months later.",
        "کمپنیاں ایک دوسرے کو جو قیمت دیتی ہیں۔ اس کا اثر کچھ مہینے بعد دکانوں تک پہنچ سکتا ہے۔",
        "year",
        revised=True,
    ),
    Figure(
        "MICH",
        "Inflation that people expect",
        "inflation",
        "%",
        1,
        "What Americans expect for the next year. The Fed fears that people get used to high"
        " inflation.",
        "امریکی عوام اگلے ایک سال میں جتنی مہنگائی کی توقع رکھتے ہیں۔ "
        "Fed کو ڈر ہوتا ہے کہ لوگ زیادہ مہنگائی کے عادی نہ ہو جائیں۔",
        revised=True,
    ),
    # --------------------------------------------------------------------------- jobs
    Figure(
        "UNRATE",
        "Unemployment",
        "jobs",
        "%",
        1,
        "People who look for work and have none. A rise makes rate cuts more likely.",
        "وہ لوگ جو کام ڈھونڈ رہے ہیں مگر ملا نہیں۔ یہ بڑھے تو شرح سود کم ہونے کا امکان بڑھتا ہے۔",
        revised=True,
    ),
    Figure(
        "PAYEMS",
        "New jobs in a month",
        "jobs",
        "K",
        0,
        "Nonfarm payrolls: jobs added in the month. It is corrected in the two months after.",
        "Nonfarm Payrolls: ایک مہینے میں کتنی نئی نوکریاں بنیں۔ اگلے دو مہینوں میں یہ عدد درست بھی کیا جاتا ہے۔",
        "change",
        revised=True,
    ),
    Figure(
        "ICSA",
        "New jobless claims",
        "jobs",
        "K",
        0,
        "People who asked for unemployment money for the first time, each week. It is one of the"
        " earliest signs of trouble.",
        "ہر ہفتے کتنے لوگوں نے پہلی بار بے روزگاری کی رقم مانگی۔ مسئلہ شروع ہو تو سب سے پہلے یہیں نظر آتا ہے۔",
        scale=1e-3,
        revised=True,
    ),
    Figure(
        "JTSJOL",
        "Open jobs",
        "jobs",
        "M",
        1,
        "Places that companies want to fill. Many open jobs push wages up.",
        "وہ جگہیں جو کمپنیاں بھرنا چاہتی ہیں۔ خالی جگہیں زیادہ ہوں تو تنخواہیں بڑھتی ہیں۔",
        scale=1e-3,
        revised=True,
    ),
    Figure(
        "CES0500000003",
        "Wages, year on year",
        "jobs",
        "%",
        1,
        "The average pay for an hour. When it rises fast, inflation stays high for longer.",
        "ایک گھنٹے کی اوسط تنخواہ۔ یہ تیزی سے بڑھے تو مہنگائی زیادہ دیر تک رہتی ہے۔",
        "year",
        revised=True,
    ),
    Figure(
        "SAHMREALTIME",
        "Sahm rule",
        "jobs",
        "%",
        2,
        "How far unemployment is above its low of the last year. From 0.5 on, a recession had"
        " usually begun.",
        "بے روزگاری پچھلے ایک سال کی کم ترین سطح سے کتنی اوپر ہے۔ "
        "0.5 یا اس سے زیادہ ہو تو عام طور پر recession شروع ہو چکی ہوتی ہے۔",
        revised=True,
        mark=0.5,
    ),
    # ------------------------------------------------------------------------- growth
    Figure(
        "A191RL1Q225SBEA",
        "GDP growth",
        "growth",
        "%",
        1,
        "The growth of the economy after inflation in a quarter, as a yearly rate.",
        "ایک سہ ماہی میں معیشت کتنی بڑھی، مہنگائی نکال کر اور سالانہ حساب سے۔",
        revised=True,
    ),
    Figure(
        "GDPNOW",
        "GDP estimate (GDPNow)",
        "growth",
        "%",
        1,
        "The Atlanta Fed's running estimate for the quarter that is not published yet.",
        "جس سہ ماہی کا نتیجہ ابھی نہیں آیا، اس کے لیے Atlanta Fed کا تازہ اندازہ۔",
        revised=True,
    ),
    Figure(
        "RSAFS",
        "Retail sales, year on year",
        "growth",
        "%",
        1,
        "What Americans spend in shops and online, not corrected for inflation. Two thirds of the"
        " economy is spending.",
        "امریکی دکانوں اور online کتنا خرچ کرتے ہیں (مہنگائی نکالے بغیر)۔ معیشت کا دو تہائی حصہ یہی خرچ ہے۔",
        "year",
        revised=True,
    ),
    Figure(
        "INDPRO",
        "Industry, year on year",
        "growth",
        "%",
        1,
        "What factories, mines and power stations produce. It matters for oil, gas and silver.",
        "Factories، کانیں اور بجلی گھر کتنا بناتے ہیں۔ یہ oil، gas اور چاندی کے لیے اہم ہے۔",
        "year",
        revised=True,
    ),
    Figure(
        "HOUST",
        "New houses",
        "growth",
        "K",
        0,
        "Houses begun, as a yearly rate. Building reacts first when interest rates change.",
        "کتنے نئے گھر بننا شروع ہوئے، سالانہ حساب سے۔ شرح سود بدلے تو سب سے پہلے اثر یہیں آتا ہے۔",
        revised=True,
    ),
    Figure(
        "UMCSENT",
        "Mood of consumers",
        "growth",
        "",
        1,
        "How Americans see their money and the economy (University of Michigan).",
        "امریکی لوگ اپنے پیسوں اور معیشت کے بارے میں کیسا محسوس کرتے ہیں (University of Michigan)۔",
        revised=True,
    ),
    Figure(
        "RECPROUSM156N",
        "Chance of a recession now",
        "growth",
        "%",
        1,
        "A model's estimate that the economy already is in a recession. It comes two months late.",
        "ایک model کا اندازہ کہ معیشت اس وقت recession میں ہے یا نہیں۔ یہ دو مہینے دیر سے آتا ہے۔",
        revised=True,
    ),
    # ------------------------------------------------------------------------- stress
    Figure(
        "^VIX",
        "VIX, fear in shares",
        "stress",
        "",
        1,
        "How much movement traders expect in the S&P 500 for 30 days. Above 30 there is fear, below"
        " 15 calm.",
        "Traders اگلے 30 دن S&P 500 میں کتنی ہلچل کی توقع رکھتے ہیں۔ 30 سے اوپر ڈر، 15 سے نیچے سکون۔",
        provider="yahoo",
    ),
    Figure(
        "^MOVE",
        "MOVE, fear in bonds",
        "stress",
        "",
        0,
        "The same for American bonds. When it jumps, other markets often become restless too.",
        "وہی چیز امریکی bonds کے لیے۔ یہ اچانک بڑھے تو اکثر باقی markets بھی بے چین ہو جاتی ہیں۔",
        provider="yahoo",
    ),
    Figure(
        "GVZCLS",
        "Fear in gold",
        "stress",
        "",
        1,
        "How much movement traders expect in gold for 30 days.",
        "Traders اگلے 30 دن سونے میں کتنی ہلچل کی توقع رکھتے ہیں۔",
    ),
    Figure(
        "OVXCLS",
        "Fear in oil",
        "stress",
        "",
        1,
        "How much movement traders expect in oil for 30 days.",
        "Traders اگلے 30 دن oil میں کتنی ہلچل کی توقع رکھتے ہیں۔",
    ),
    Figure(
        "BAMLH0A0HYM2",
        "Credit spread, weak companies",
        "stress",
        "%",
        2,
        "How much more weak companies pay than the government. A fast rise says that lenders are"
        " afraid. Free only for the last three years.",
        "کمزور کمپنیاں حکومت کے مقابلے میں کتنا زیادہ سود دیتی ہیں۔ یہ تیزی سے بڑھے تو قرض دینے والے ڈر رہے ہیں۔ "
        "مفت میں صرف پچھلے تین سال ملتے ہیں۔",
    ),
    Figure(
        "NFCI",
        "Financial conditions",
        "stress",
        "",
        2,
        "105 measures in one, from the Chicago Fed. Above zero, money is harder to get than usual.",
        "Chicago Fed کے 105 پیمانے ایک عدد میں۔ صفر سے اوپر ہو تو پیسہ عام دنوں سے مشکل سے ملتا ہے۔",
        revised=True,
        mark=0,
    ),
    # -------------------------------------------------------------------------- money
    Figure(
        "LIQUIDITY",
        "Dollars in the system",
        "money",
        "T$",
        2,
        "The Fed's balance sheet less the money that is parked at the Treasury and in reverse"
        " repo. More of it often helps shares and crypto, but not every week.",
        "Fed کی balance sheet میں سے وہ پیسہ نکال کر جو Treasury اور reverse repo میں رکا ہوا ہے۔ "
        "یہ بڑھے تو اکثر shares اور crypto کو فائدہ ہوتا ہے، مگر ہر ہفتے نہیں۔",
        provider="own",
    ),
    Figure(
        "WALCL",
        "Fed balance sheet",
        "money",
        "T$",
        2,
        "All that the Fed owns. When it buys bonds, new money enters the system.",
        "Fed کے پاس جو کچھ ہے۔ جب وہ bonds خریدتا ہے تو system میں نیا پیسہ آتا ہے۔",
        scale=1e-6,
        revised=True,
    ),
    Figure(
        "WTREGEN",
        "Treasury's account",
        "money",
        "T$",
        2,
        "The government's own account at the Fed. When it fills up, dollars leave the markets.",
        "Fed میں حکومت کا اپنا account۔ جب یہ بھرتا ہے تو ڈالر markets سے نکلتے ہیں۔",
        scale=1e-6,
        revised=True,
    ),
    Figure(
        "RRPONTSYD",
        "Reverse repo",
        "money",
        "T$",
        3,
        "Money that funds park at the Fed overnight. When it is nearly empty, a reserve of the"
        " system is used up.",
        "Funds رات بھر کے لیے جو پیسہ Fed کے پاس رکھتے ہیں۔ یہ تقریباً خالی ہو تو system کا ایک سہارا ختم ہو چکا ہے۔",
        scale=1e-3,
    ),
    Figure(
        "M2SL",
        "Money supply M2, year on year",
        "money",
        "%",
        1,
        "All money in accounts and cash. Very fast growth came before the inflation of 2021.",
        "Accounts اور نقد میں موجود تمام پیسہ۔ 2021 کی مہنگائی سے پہلے یہ بہت تیزی سے بڑھا تھا۔",
        "year",
        revised=True,
    ),
]
BY_ID = {f.id: f for f in FIGURES}
# Needed for the calculations and the charts, but not shown as a figure of their own.
HELPERS = ["EFFR", "DFEDTARL", "USREC", "A191RO1Q156NBEA"]


class Market(NamedTuple):
    code: str  # at the CFTC
    name: str
    symbol: str  # of our instrument that moves with it
    against: bool = False  # the instrument falls when this future rises
    financial: bool = True


MARKETS = [
    Market("088691", "Gold", "GOLD", financial=False),
    Market("084691", "Silver", "SILVER", financial=False),
    Market("085692", "Copper", "COPPER", financial=False),
    Market("067651", "WTI oil", "WTI", financial=False),
    Market("06765T", "Brent oil", "BRENT", financial=False),
    Market("023651", "Natural gas", "XNGUSD", financial=False),
    Market("13874A", "S&P 500", "US500"),
    Market("209742", "Nasdaq 100", "US100"),
    Market("1170E1", "VIX", "VIX"),
    Market("043602", "US 10-year bond", "US10Y", against=True),
    Market("042601", "US 2-year bond", "US02Y", against=True),
    Market("098662", "Dollar index", "DXY"),
    Market("099741", "Euro", "EURUSD"),
    Market("096742", "British pound", "GBPUSD"),
    Market("097741", "Japanese yen", "USDJPY", against=True),
    Market("092741", "Swiss franc", "USDCHF", against=True),
    Market("090741", "Canadian dollar", "USDCAD", against=True),
    Market("232741", "Australian dollar", "AUDUSD"),
    Market("112741", "New Zealand dollar", "NZDUSD"),
    Market("133741", "Bitcoin", "BTCUSD"),
    Market("146021", "Ether", "ETHUSD"),
]

# Prices of markets above that the brokers' instruments leave out, by their symbol: at Yahoo.
OTHER_PRICES = {
    "COPPER": ("HG=F", "Copper"),
    "USDCAD": ("CAD=X", "USDCAD"),
    "BTCUSD": ("BTC-USD", "Bitcoin"),
}
