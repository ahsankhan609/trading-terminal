import type { ReactNode } from "react";
import { Hint } from "@/components/Hint";
import type { Habit, Words } from "@/lib/macro";
import { Say } from "./parts";

type Trader = { name: string; about: string; more: Words };

/** The groups of the COT report. The order is the one on the screen. */
export const WHO: Record<string, Trader> = {
  managed: {
    name: "Money managers",
    about: "Funds that trade for profit. Counted as big traders",
    more: {
      english:
        "Hedge funds and other funds that trade futures with the money of their clients. They want neither the gold nor the oil, only the profit. " +
        "Most of them follow the trend: they buy while the price rises, and that pushes it up further. When most of them are already in, few are left to buy. " +
        "If bad news comes then, they all sell at once, and the price can fall fast.",
      urdu:
        "یہ hedge funds اور دوسرے فنڈ ہیں جو اپنے گاہکوں کے پیسے سے futures کی trading کرتے ہیں۔ انہیں سونا یا تیل نہیں چاہیے، صرف منافع چاہیے۔ " +
        "ان میں سے زیادہ تر trend کے ساتھ چلتے ہیں: قیمت بڑھتی ہے تو خریدتے ہیں، اور اس سے قیمت اور اوپر جاتی ہے۔ جب زیادہ تر پہلے ہی خرید چکے ہوں تو نئے خریدار کم رہ جاتے ہیں۔ " +
        "ایسے میں کوئی بری خبر آئے تو سب ایک ساتھ بیچتے ہیں، اور قیمت تیزی سے گر سکتی ہے۔",
    },
  },
  asset: {
    name: "Asset managers",
    about: "Pension and investment funds, slow and long term. Counted as big traders",
    more: {
      english:
        "Pension funds, insurers and large investment funds. They hold positions for months or years and move huge sums, so their buying supports a price slowly but for long. " +
        "They often buy futures only to be invested at once, or to protect shares and bonds that they own. So a change over many weeks says more than one week.",
      urdu:
        "یہ pension فنڈ، insurance کمپنیاں اور بڑے سرمایہ کاری فنڈ ہیں۔ یہ مہینوں یا سالوں کے لیے پوزیشن رکھتے ہیں اور ان کی رقم بہت بڑی ہوتی ہے، اس لیے ان کی خریداری قیمت کو آہستہ مگر دیر تک سہارا دیتی ہے۔ " +
        "اکثر یہ futures صرف اپنے شیئرز اور bonds کو بچانے کے لیے لیتے ہیں۔ اس لیے ایک ہفتے کی تبدیلی سے زیادہ اہم کئی ہفتوں کا رخ ہے۔",
    },
  },
  leveraged: {
    name: "Hedge funds",
    about: "Fast, with borrowed money. Counted as big traders",
    more: {
      english:
        "Funds that trade quickly and with borrowed money. Because the money is borrowed, they must close a losing position early, and that makes moves sharper. " +
        "Take care: they are often sold in bond and share futures only because they own the bonds or shares themselves. Then it is no bet on falling prices.",
      urdu:
        "یہ فنڈ تیزی سے اور ادھار کے پیسے سے trading کرتے ہیں۔ پیسہ ادھار کا ہونے کی وجہ سے نقصان ہو تو انہیں جلدی نکلنا پڑتا ہے، اور اس سے قیمت کی حرکت اور تیز ہو جاتی ہے۔ " +
        "احتیاط: bonds اور شیئرز کے futures میں یہ اکثر صرف اس لیے short ہوتے ہیں کہ اصل bonds یا شیئرز ان کے پاس ہوتے ہیں۔ تب یہ قیمت گرنے کی شرط نہیں ہوتی۔",
    },
  },
  producers: {
    name: "Producers and users",
    about: "They protect their business, such as mines and refineries",
    more: {
      english:
        "Companies that really have or need the goods: mines, oil companies, refineries, jewellers. A gold mine sells futures today so that its future gold has a fixed price. " +
        "So they are nearly always sold, and that does not mean that they expect a fall. They sell more when the price is high and less when it is low, which slows large moves. " +
        "It is worth a look when they suddenly sell far less than usual: then they find the price low.",
      urdu:
        "یہ وہ کمپنیاں ہیں جن کے پاس اصل مال ہے یا جنہیں اس کی ضرورت ہے: سونے کی کانیں، تیل کی کمپنیاں، refineries اور زیور بنانے والے۔ سونے کی کان آج ہی futures بیچ دیتی ہے تاکہ اس کے آنے والے سونے کی قیمت طے ہو جائے۔ " +
        "اس لیے یہ تقریباً ہمیشہ short رہتے ہیں، اور اس کا مطلب یہ نہیں کہ انہیں قیمت گرنے کی امید ہے۔ قیمت اونچی ہو تو زیادہ بیچتے ہیں اور کم ہو تو تھوڑا، جس سے بڑی حرکت سست پڑتی ہے۔ " +
        "جب یہ اچانک معمول سے بہت کم بیچیں تو توجہ دیں: تب ان کے خیال میں قیمت کم ہے۔",
    },
  },
  swap: {
    name: "Swap dealers",
    about: "Banks that hedge what they sold to clients",
    more: {
      english:
        "Mostly large banks. Their clients buy or sell gold or oil from the bank directly, and the bank takes the opposite position in futures so that it has no risk of its own. " +
        "So their number shows what the clients did, and is no opinion of the bank. In gold they are usually far below zero, because many clients are buyers. Do not read that as a warning.",
      urdu:
        "یہ زیادہ تر بڑے بینک ہیں۔ ان کے گاہک سونا یا تیل براہ راست بینک سے خریدتے یا بیچتے ہیں، اور بینک اپنا خطرہ ختم کرنے کے لیے futures میں سودا کر لیتا ہے۔ " +
        "اس لیے ان کا عدد گاہکوں کا کام دکھاتا ہے، بینک کی رائے نہیں۔ سونے میں یہ عام طور پر صفر سے بہت نیچے ہوتے ہیں کیونکہ بہت سے گاہک خریدار ہوتے ہیں۔ اسے خطرے کی نشانی نہ سمجھیں۔",
    },
  },
  dealers: {
    name: "Dealers",
    about: "Banks on the other side of their clients",
    more: {
      english:
        "Large banks that make the market: when a fund wants to buy, they sell to it. So their position is mostly the mirror of the funds, and no opinion of their own. " +
        "When dealers are far on one side, the funds are far on the other, and the market is crowded.",
      urdu:
        "یہ وہ بڑے بینک ہیں جو مارکیٹ چلاتے ہیں: جب کوئی فنڈ خریدنا چاہے تو یہ اسے بیچتے ہیں۔ اس لیے ان کی پوزیشن زیادہ تر فنڈز کا الٹا عکس ہوتی ہے، ان کی اپنی رائے نہیں۔ " +
        "جب dealers ایک طرف بہت زیادہ ہوں تو فنڈز دوسری طرف بہت زیادہ ہوتے ہیں، یعنی مارکیٹ میں بھیڑ ہے۔",
    },
  },
  other: {
    name: "Other large traders",
    about: "Large, but none of these",
    more: {
      english:
        "Large enough that they must report, but they fit into no other group: trading companies, family offices, some central banks and rich private traders. " +
        "Their reasons are very different, so the number alone says little. It counts more when they and the funds go the same way.",
      urdu:
        "یہ اتنے بڑے ہیں کہ انہیں رپورٹ دینی پڑتی ہے، مگر کسی اور گروپ میں نہیں آتے: trading کمپنیاں، امیر خاندانوں کے دفتر، کچھ مرکزی بینک اور بڑے نجی traders۔ " +
        "ان کی وجوہات الگ الگ ہوتی ہیں، اس لیے یہ عدد اکیلا کم بتاتا ہے۔ جب یہ اور فنڈز ایک ہی طرف جائیں تو اس کی اہمیت بڑھ جاتی ہے۔",
    },
  },
  small: {
    name: "Small traders",
    about: "Too small to report by name",
    more: {
      english:
        "Everybody whose position is too small to be reported by name, many private traders among them. They cannot move the price alone, and they often join late, when a move is nearly over. " +
        "Some traders take it as a warning when small traders are far on one side while the big ones leave.",
      urdu:
        "یہ وہ سب ہیں جن کی پوزیشن اتنی چھوٹی ہے کہ نام سے رپورٹ نہیں ہوتی، ان میں بہت سے عام لوگ ہیں۔ یہ اکیلے قیمت نہیں ہلا سکتے، اور اکثر دیر سے آتے ہیں، جب حرکت ختم ہونے والی ہو۔ " +
        "جب چھوٹے traders ایک طرف بہت زیادہ ہوں اور بڑے نکل رہے ہوں، تو کچھ لوگ اسے خبردار کرنے والی نشانی سمجھتے ہیں۔",
    },
  },
};
export const ORDER = Object.keys(WHO);

const COLUMNS = {
  bought: {
    name: "Bought",
    english: "Contracts that this group has bought and still holds (long). They earn when the price rises.",
    urdu: "وہ contracts جو اس گروپ نے خرید رکھے ہیں (long)۔ قیمت بڑھے تو انہیں فائدہ ہوتا ہے۔",
  },
  sold: {
    name: "Sold",
    english: "Contracts that this group has sold and not bought back yet (short). They earn when the price falls.",
    urdu: "وہ contracts جو اس گروپ نے بیچ رکھے ہیں اور ابھی واپس نہیں خریدے (short)۔ قیمت گرے تو انہیں فائدہ ہوتا ہے۔",
  },
  net: {
    name: "Net",
    english: "Bought less sold. Above zero, the group earns when the price rises. Below zero, it earns when the price falls.",
    urdu: "خریدے ہوئے میں سے بیچے ہوئے نکال کر۔ صفر سے اوپر ہو تو قیمت بڑھنے پر فائدہ ہے، اور صفر سے نیچے ہو تو قیمت گرنے پر۔",
  },
  share: {
    name: "Of all",
    english: "Net as a part of all open contracts. It makes large and small markets comparable: 30% is a lot, 2% is nearly nothing.",
    urdu: "Net تمام کھلے contracts کا کتنا حصہ ہے۔ اس سے بڑی اور چھوٹی مارکیٹ کا مقابلہ ہو سکتا ہے: 30% بہت زیادہ ہے، 2% تقریباً کچھ نہیں۔",
  },
  week: {
    name: "In a week",
    english:
      "How much net changed since the report a week before. A plus means that they became more bullish. This can be new buying, or only sellers who closed: the second is weaker.",
    urdu:
      "پچھلے ہفتے کی رپورٹ کے مقابلے میں Net کتنا بدلا۔ جمع کا نشان ہو تو وہ زیادہ bullish ہوئے۔ یہ نئی خریداری ہو سکتی ہے، یا صرف بیچنے والے نکلے ہوں: دوسری صورت کمزور ہے۔",
  },
  rank: {
    name: "3 years",
    english: "The place of net among the reports of three years: 100 is the most bullish, 0 the most bearish. From 90 up and from 10 down, the market is crowded.",
    urdu: "تین سال کی رپورٹوں میں Net کی جگہ: 100 سب سے زیادہ bullish، اور 0 سب سے زیادہ bearish۔ 90 سے اوپر اور 10 سے نیچے مارکیٹ میں بھیڑ ہوتی ہے۔",
  },
};

/** The name of a column, with its meaning. */
export function Column({ id }: { id: keyof typeof COLUMNS }) {
  const { name, ...words } = COLUMNS[id];
  return <Hint focusable tip={() => <Say words={words} className="max-w-none" />}>{name}</Hint>;
}

/** What was measured with our own prices, in both languages. */
function measured({ same_week: [hits, weeks], same_week_is_luck, week_after: [later, after], week_after_is_luck }: Habit, market: string): Words {
  const [with_, against] = [hits * 2 >= weeks, later * 2 < after];
  return {
    english:
      (same_week_is_luck
        ? `Measured over three years: in the same week, the price of ${market} had no clear connection with what they did. `
        : `Measured over three years: in ${with_ ? hits : weeks - hits} of ${weeks} weeks, the price of ${market} went ${with_ ? "the way they went" : "against them"}. `) +
      (week_after_is_luck
        ? "For the week after the report came out, their last step told nothing."
        : `In the week after the report came out, it went ${against ? "against them" : "their way"} in ${against ? after - later : later} of ${after} weeks.`),
    urdu:
      (same_week_is_luck
        ? `تین سال کی پیمائش: ${market} کی قیمت کا اسی ہفتے ان سے کوئی واضح تعلق نہیں ملا۔ `
        : `تین سال کی پیمائش: ${weeks} میں سے ${with_ ? hits : weeks - hits} ہفتوں میں ${market} کی قیمت ${with_ ? "اسی طرف گئی جدھر یہ گئے" : "ان کے الٹ گئی"}۔ `) +
      (week_after_is_luck
        ? "مگر رپورٹ چھپنے کے بعد والے ہفتے کے بارے میں ان کا آخری قدم کچھ نہیں بتاتا۔"
        : `رپورٹ چھپنے کے بعد والے ہفتے میں قیمت ${after} میں سے ${against ? after - later : later} بار ${against ? "ان کے الٹ" : "انہی کی طرف"} گئی۔`),
  };
}

/** The name of a group, with who they are and how they move the price of this market. */
export function TraderName({ who, market, habit }: { who: string; market: string; habit?: Habit }) {
  const trader = WHO[who];
  if (!trader) return who;
  const tip = (): ReactNode => (
    <>
      <p className="mb-2 font-semibold text-primary">{trader.name}</p>
      <Say words={trader.more} className="max-w-none" />
      {habit && <div className="mt-3 border-t pt-3"><Say words={measured(habit, market)} className="max-w-none" /></div>}
      <p className="mt-3 text-sm text-muted-foreground">
        Written by Claude, an AI model, when this app was built.{habit && " The weeks are counted with our own prices. Going together does not prove that they moved the price."}
      </p>
    </>
  );
  return <Hint focusable width={560} tip={tip}>{trader.name}</Hint>;
}
