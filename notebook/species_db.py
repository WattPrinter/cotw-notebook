"""Offline species encyclopedia: Chinese names, classes, medal thresholds, senses,
24h Drink/Feed/Rest schedules, exact fur spawn probabilities from fur_tables.json,
fur_gallery image matching, and game-style silhouette logos.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from . import fur_gallery, paths

# Companion app 1-based contiguous reserve index -> game ReserveId
COMPANION_TO_GAME_RESERVE: dict[int, int] = {
    1: 0,   # Hirschfelden
    2: 1,   # Layton Lake
    3: 2,   # Medved-Taiga
    4: 3,   # Vurhonga
    5: 4,   # Parque Fernando
    6: 6,   # Yukon Valley
    7: 8,   # Cuatro Colinas
    8: 9,   # Silver Ridge Peaks
    9: 10,  # Te Awaroa
    10: 11, # Rancho del Arroyo
    11: 12, # Mississippi Acres
    12: 13, # Revontuli Coast
    13: 14, # New England Mountains
    14: 16, # Emerald Coast
    15: 17, # Sundarpatan
    16: 18, # Salzwiesen Park
    17: 19, # Askiy Ridge
    18: 20, # Scotland
    19: 21, # Peru
    20: 22, # Goodnight Ranch (Texas)
}
GAME_TO_COMPANION_RESERVE: dict[int, int] = {v: k for k, v in COMPANION_TO_GAME_RESERVE.items()}

SPECIES_ZH: dict[str, str] = {
    "PLAINS_BISON": "平原野牛",
    "EUROPEAN_BISON": "欧洲野牛",
    "WOOD_BISON": "美洲森林野牛",
    "ROCKY_MOUNTAIN_ELK": "洛基山麋鹿",
    "ROOSEVELT_ELK": "罗斯福麋鹿",
    "MANITOBAN_ELK": "马尼托巴麋鹿",
    "MULE_DEER": "骡鹿",
    "BLACKTAIL_DEER": "黑尾鹿",
    "WHITETAIL_DEER": "白尾鹿",
    "RED_DEER": "红鹿",
    "FALLOW_DEER": "黇鹿",
    "ROE_DEER": "狍鹿",
    "AXIS_DEER": "花鹿",
    "SIKA_DEER": "梅花鹿",
    "HOG_DEER": "豚鹿",
    "SAMBAR": "水鹿",
    "JAVAN_RUSA": "爪哇水鹿",
    "BARASINGHA": "沼鹿",
    "BLACKBUCK": "印度黑羚",
    "PRONGHORN": "叉角羚",
    "BIGHORN_SHEEP": "大角羊",
    "DESERT_BIGHORN_SHEEP": "沙漠大角羊",
    "MOUNTAIN_GOAT": "落基山羊",
    "MOUNTAIN_LION": "美洲狮",
    "PUMA": "美洲狮（南美）",
    "BLACK_BEAR": "美洲黑熊",
    "GRIZZLY_BEAR": "灰熊",
    "BROWN_BEAR": "欧亚棕熊",
    "MERRIAM_TURKEY": "梅里亚姆火鸡",
    "RIO_GRANDE_TURKEY": "格兰德河火鸡",
    "EASTERN_WILD_TURKEY": "东部野生火鸡",
    "MOOSE": "驼鹿",
    "CARIBOU": "北美驯鹿",
    "REINDEER": "驯鹿",
    "GRAY_WOLF": "灰狼",
    "IBERIAN_WOLF": "伊比利亚狼",
    "COYOTE": "郊狼",
    "RED_FOX": "赤狐",
    "GRAY_FOX": "灰狐",
    "TIBETAN_FOX": "藏狐",
    "SNOW_LEOPARD": "雪豹",
    "BENGAL_TIGER": "孟加拉虎",
    "LION": "非洲狮",
    "CAPE_BUFFALO": "非洲水牛",
    "WATER_BUFFALO": "亚洲水牛",
    "BANTENG": "爪哇野牛",
    "WILD_BOAR": "野猪",
    "FERAL_PIG": "野化猪",
    "WARTHOG": "疣猪",
    "COLLARED_PECCARY": "领西貒",
    "SALTWATER_CROCODILE": "湾鳄",
    "AMERICAN_ALLIGATOR": "美洲短吻鳄",
    "EASTERN_GRAY_KANGAROO": "东部灰袋鼠",
    "MALLARD": "绿头鸭",
    "CANADA_GOOSE": "加拿大雁",
    "EURASIAN_LYNX": "欧亚猞猁",
    "MEXICAN_BOBCAT": "墨西哥短尾猫",
    "BOBCAT": "短尾猫",
    "SPRINGBOK": "跳羚",
    "GEMSBOK": "南非剑羚",
    "BLUE_WILDEBEEST": "蓝角马",
    "LESSER_KUDU": "小旋角羚",
    "SCRUB_HARE": "灌木兔",
    "EUROPEAN_RABBIT": "欧洲穴兔",
    "WHITE_TAILED_JACKRABBIT": "白尾长耳大野兔",
    "BLUE_SHEEP": "岩羊",
    "TAHR": "喜马拉雅塔尔羊",
    "YAK": "野牦牛",
    "NORTHERN_RED_MUNTJAC": "赤麂",
    "WOOLY_HARE": "高原兔",
    "RING_NECKED_PHEASANT": "环颈雉",
    "IBERIAN_MOUFLON": "伊比利亚盘羊",
    "SOUTHEASTERN_SPANISH_IBEX": "东南西班牙羱羊",
    "BECEITE_IBEX": "贝塞特羱羊",
    "GREDOS_IBEX": "格雷多斯羱羊",
    "RONDA_IBEX": "龙达羱羊",
    "CHAMOIS": "岩羚羊",
    "FERAL_GOAT": "野化山羊",
    "NILGAI": "蓝牛羚",
    "ANKOLE_WATUSI": "安科拉长角牛",
    "PERE_DAVIDS_DEER": "麋鹿",
    "SCIMITAR_HORNED_ORYX": "弯角剑羚",
}

FUR_ZH: dict[str, str] = {
    "Albino": "白化",
    "Melanistic": "黑化",
    "Leucistic": "白变",
    "Piebald": "花斑",
    "Erythristic": "赤化",
    "Brown": "棕色",
    "Light Brown": "浅棕",
    "Dark Brown": "深棕",
    "Dark": "深色",
    "Black": "黑色",
    "Grey": "灰色",
    "Gray": "灰色",
    "Light Grey": "浅灰",
    "Dark Grey": "深灰",
    "White": "白色",
    "Blonde": "浅金",
    "Cinnamon": "肉桂",
    "Dilute": "淡化",
    "Mocha": "摩卡",
    "Tan": "棕褐",
    "Orange": "橙棕",
    "Red": "红棕",
    "Yellow": "黄褐",
    "Olive": "橄榄",
    "Spotted": "斑点",
    "Ashen": "灰烬",
    "Sable": "黑貂",
    "Spirit": "幽灵",
    "Dusky": "暮色",
    "Ochre": "赭石",
    "Gold": "金色",
    "Silver": "银灰",
    "Cream": "奶油",
    "Beige": "米色",
    "Bronze": "古铜",
    "Hybrid": "杂交",
    "Eclipse": "蚀羽",
    "Common": "普通",
    "Piebald Variation 1": "花斑 I型",
    "Piebald Variation 2": "花斑 II型",
}

# Verified classic COTW 24h schedules: (start_hour, end_hour, kind) where kind in {'drink','feed','rest'}
DEFAULT_SCHEDULES: dict[str, list[tuple[float, float, str]]] = {
    "PLAINS_BISON": [(0, 4, "rest"), (4, 8, "feed"), (8, 12, "drink"), (12, 16, "rest"), (16, 20, "feed"), (20, 24, "rest")],
    "ROCKY_MOUNTAIN_ELK": [(0, 4, "rest"), (4, 8, "drink"), (8, 12, "feed"), (12, 16, "rest"), (16, 20, "feed"), (20, 24, "rest")],
    "MULE_DEER": [(0, 5, "rest"), (5, 9, "feed"), (9, 12, "drink"), (12, 16, "rest"), (16, 20, "feed"), (20, 24, "rest")],
    "PRONGHORN": [(0, 5, "rest"), (5, 9, "feed"), (9, 13, "rest"), (13, 17, "feed"), (17, 20, "drink"), (20, 24, "rest")],
    "BIGHORN_SHEEP": [(0, 4, "rest"), (4, 8, "feed"), (8, 12, "drink"), (12, 16, "rest"), (16, 20, "feed"), (20, 24, "rest")],
    "MOUNTAIN_GOAT": [(0, 5, "rest"), (5, 9, "feed"), (9, 12, "rest"), (12, 15, "drink"), (15, 20, "feed"), (20, 24, "rest")],
    "MOUNTAIN_LION": [(0, 3, "drink"), (3, 7, "feed"), (7, 13, "rest"), (13, 17, "feed"), (17, 21, "rest"), (21, 24, "drink")],
    "BLACK_BEAR": [(0, 4, "feed"), (4, 8, "drink"), (8, 16, "rest"), (16, 20, "feed"), (20, 24, "drink")],
    "MERRIAM_TURKEY": [(0, 4, "rest"), (4, 11, "feed"), (11, 14, "rest"), (14, 18, "feed"), (18, 24, "rest")],
    "WHITETAIL_DEER": [(0, 5, "rest"), (5, 8, "feed"), (8, 12, "drink"), (12, 16, "rest"), (16, 20, "feed"), (20, 24, "rest")],
    "BLACKTAIL_DEER": [(0, 5, "rest"), (5, 9, "feed"), (9, 13, "rest"), (13, 17, "feed"), (17, 20, "drink"), (20, 24, "rest")],
    "RED_DEER": [(0, 6, "rest"), (6, 10, "drink"), (10, 14, "rest"), (14, 18, "feed"), (18, 22, "feed"), (22, 24, "rest")],
    "MOOSE": [(0, 5, "rest"), (5, 9, "feed"), (9, 12, "rest"), (12, 16, "drink"), (16, 20, "feed"), (20, 24, "rest")],
    "FALLOW_DEER": [(0, 6, "rest"), (6, 10, "feed"), (10, 13, "drink"), (13, 17, "rest"), (17, 21, "feed"), (21, 24, "rest")],
    "GRAY_WOLF": [(0, 3, "drink"), (3, 7, "feed"), (7, 14, "rest"), (14, 18, "feed"), (18, 24, "drink")],
    "GRIZZLY_BEAR": [(0, 4, "feed"), (4, 8, "drink"), (8, 16, "rest"), (16, 20, "feed"), (20, 24, "rest")],
    "ANKOLE_WATUSI": [(0, 3, "rest"), (3, 6, "feed"), (6, 9, "drink"), (9, 12, "rest"), (12, 18, "feed"), (18, 24, "rest")],
    "PERE_DAVIDS_DEER": [(0, 5, "rest"), (5, 9, "feed"), (9, 12, "drink"), (12, 16, "rest"), (16, 20, "feed"), (20, 24, "rest")],
    "SCIMITAR_HORNED_ORYX": [(0, 4, "rest"), (4, 9, "feed"), (9, 16, "rest"), (16, 21, "feed"), (21, 24, "drink")],
}

FALLBACK_SCHEDULE: list[tuple[float, float, str]] = [
    (0, 5, "rest"),
    (5, 9, "feed"),
    (9, 12, "drink"),
    (12, 16, "rest"),
    (16, 20, "feed"),
    (20, 24, "rest"),
]

CALLER_NAMES_ZH: dict[int, str] = {
    1: "通用诱鸣笛",
    2: "鹿类诱鸣器",
    3: "麋鹿长鸣器",
    4: "驼鹿诱鸣器",
    5: "掠食者哀鸣器（受惊兔/小鹿）",
    6: "野猪诱鸣器",
    7: "水禽/雁鸭哨",
    8: "火鸡盒式/嘴吹诱鸣器",
    9: "气味诱饵喷雾",
}


@dataclass(frozen=True)
class FurEntry:
    en_name: str
    zh_name: str
    gender: str          # "male" | "female" | "both"
    probability_pct: float
    rarity_zh: str       # "普通" | "少见" | "稀有" | "极稀有" | "传奇 G1"
    rarity_key: str      # "common" | "uncommon" | "rare" | "very_rare" | "great_one"
    image_path: Path | None


@dataclass(frozen=True)
class SpeciesInfo:
    code: str            # e.g. "PLAINS_BISON"
    en_name: str         # e.g. "Plains Bison"
    zh_name: str         # e.g. "平原野牛"
    latin: str
    animal_class: int    # 1..9
    max_difficulty: int  # 3, 5, 9, 10
    min_weight: float
    max_weight: float
    silver: float
    gold: float
    diamond: float
    sense_sight: int
    sense_hearing: int
    sense_smell: int
    callers_zh: tuple[str, ...]
    reserve_ids: tuple[int, ...]
    schedule: tuple[tuple[float, float, str], ...]
    silhouette_group: str
    habit_note: str
    furs: tuple[FurEntry, ...]


def _title_from_code(code: str) -> str:
    return " ".join(w.capitalize() for w in code.split("_"))


@lru_cache(maxsize=1)
def _official_fur_zh() -> tuple[dict[str, str], dict[str, str]]:
    p = paths.package_data_dir() / "fur_zh_official.json"
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    by_low = {str(k).lower(): str(v) for k, v in raw.items()}
    by_norm = {fur_gallery.normalize(k): str(v) for k, v in raw.items()}
    return by_low, by_norm


def _translate_fur(en_name: str) -> str:
    by_low, by_norm = _official_fur_zh()
    low = en_name.lower()
    if low in by_low:
        return by_low[low]
    norm = fur_gallery.normalize(en_name)
    if norm in by_norm:
        return by_norm[norm]
    if en_name in FUR_ZH:
        return FUR_ZH[en_name]
    if low.startswith("fabled ") or "great one" in low:
        sub = en_name[7:].strip() if low.startswith("fabled ") else en_name
        sub_zh = by_low.get(sub.lower()) or FUR_ZH.get(sub, sub)
        return f"珍稀{sub_zh}"
    for k, v in FUR_ZH.items():
        if k.lower() == low:
            return v
    return en_name


def _classify_rarity(en_name: str, pct: float) -> tuple[str, str]:
    low = en_name.lower()
    if "fabled" in low or "great one" in low:
        return "传奇 G1", "great_one"
    if pct <= 0.12:
        return "极稀有", "very_rare"
    if pct <= 1.2:
        return "稀有", "rare"
    if pct <= 12.0:
        return "少见", "uncommon"
    return "普通", "common"


SPECIES_HABIT_NOTES: dict[str, str] = {
    "BLACK_BEAR": "喜隐蔽于茂密灌木丛与深林边缘，嗅觉极敏锐；饮水期常沿林边湖岸悄然现身，建议保持逆风远距架点。",
    "PLAINS_BISON": "成群活动于开阔草甸、河谷与缓坡地带，视野开阔且警觉性偏低，受惊奔逃速度较慢，适合大口径正面狙击。",
    "ROCKY_MOUNTAIN_ELK": "偏爱高山草甸、林线交界与开阔湖畔，听觉敏锐；使用麋鹿长鸣器在饮水期前后极易引出公鹿。",
    "MULE_DEER": "常见于山坡灌丛、稀疏松林与河谷草场，警觉性适中，饮水期常以小群出现在开阔湖滩。",
    "PRONGHORN": "栖息于极度开阔的平原草场与低矮灌木区，视觉极佳、奔跑极快，建议利用地形掩体远距离狙杀。",
    "BIGHORN_SHEEP": "偏爱岩石山坡、河谷崖壁与高山草甸，常结伴沿湖岸坡地饮水，注意提前观察高处山脊。",
    "MOUNTAIN_GOAT": "常年栖息在陡峭雪山岩壁与高海拔山脊，落单或小群活动，高差极大，射击时留意弹道与坠落位置。",
    "MOUNTAIN_LION": "独行潜行于岩石峡谷、密林与水源周边，常在夜间/清晨饮水；听到警戒低吼时注意周边灌丛动静。",
    "PUMA": "独行潜行于岩石峡谷、密林与水源周边，常在夜间/清晨饮水；听到警戒低吼时注意周边灌丛动静。",
    "MERRIAM_TURKEY": "活跃于开阔林地、草坡与灌木丛缘，视觉极敏锐但嗅觉较弱，使用火鸡诱鸣器配合隐蔽伏击效果极佳。",
    "WHITETAIL_DEER": "偏爱河谷林缘、农田与水边灌木带，集群明显，饮水期在固定湖岸刷点非常稳定。",
    "BLACKTAIL_DEER": "喜栖息于潮湿茂密针叶林与灌木丛中，行动隐蔽，清晨与傍晚多在林边水岸活动。",
    "RED_DEER": "偏好开阔林地、山谷草坡与大型湖泊，大公鹿常在饮水期现身开阔岸线，叫声辨识度极高。",
    "FALLOW_DEER": "常见于低地草场、河岸与稀疏林地，喜欢在平坦水岸成群饮水，非常适合刷图。",
    "MOOSE": "偏爱湿地、沼泽、浅水湖湾与河岸灌木丛，体型硕大、饮水点集中，注意避开近距离受惊冲撞。",
    "GRIZZLY_BEAR": "栖息于寒带密林、河滩与沼泽周边，嗅觉极强，饮水期多在开阔河湾独自活动。",
    "BROWN_BEAR": "喜藏身于泰加针叶林与厚密灌丛，夜间与清晨多沿冰湖和河岸饮水。",
    "GRAY_WOLF": "成群游荡于林地、雪原与山谷，听觉嗅觉俱佳；遭遇狼群主动包围时注意保持冷静点射头领。",
    "COYOTE": "极其警觉、喜藏草丛与灌木带，独行或成对出现，建议利用受惊兔诱鸣器在隐蔽掩体中守株待兔。",
    "RED_FOX": "体小隐蔽、偏好灌木丛、高草与林缘地带，感官极其灵敏，需低姿逆风接近。",
    "LION": "栖息于稀树草原灌木丛与水源周边，清晨与正午常在水塘边饮水，谨防近距离反击。",
    "CAPE_BUFFALO": "成群聚集在草原湿地、芦苇荡与水塘边，极具攻击性，务必携带大口径并备好退路。",
    "SALTWATER_CROCODILE": "盘踞于海滩浅水、红树林河口与泥滩，沿海岸线巡逻即可高效发现，瞄准颈椎可一击必杀。",
    "BENGAL_TIGER": "独行隐蔽于茂密竹林、高草与隐蔽湖泊，极具反猎杀威胁，饮水期务必远距离先手观察。",
    "ANKOLE_WATUSI": "古德奈特牧场标志性 8 级大型牛科，常成群活动于开阔牧场与峡谷水源；06:00–09:00 为饮水期，大角公母均有战利品评分。",
    "PERE_DAVIDS_DEER": "古德奈特牧场特色 6 级鹿科，喜栖息于牧场湿地、河谷草甸与湖畔，角型独特，适合 6 级步枪远距狙击。",
    "SCIMITAR_HORNED_ORYX": "古德奈特牧场珍稀（Great One）主打 6 级羚羊！拥有 6 种传奇珍稀毛色，21:00–00:00 夜间饮水，适合夜视/架点刷珍稀。",
}

GROUP_HABIT_DEFAULTS: dict[str, str] = {
    "bear": "喜隐蔽于茂密灌木丛与林缘地带，嗅觉敏锐，饮水期多现身林边湖岸。",
    "bison": "偏好开阔草甸与缓坡河谷，常成群活动，体型庞大易于发现。",
    "elk": "活跃于高山草甸、林线与大型湖泊岸边，听觉敏锐。",
    "deer": "常见于林缘灌木丛、草坡与河谷水岸，饮水期聚集度较高。",
    "cat": "独行潜行于密林与岩石灌丛，行动隐蔽，夜间与清晨活跃。",
    "canine": "警觉性高，喜藏草丛与林缘，听觉与嗅觉均较敏锐。",
    "sheep": "偏爱高海拔岩壁、山脊与陡坡草甸，视野开阔。",
    "bird": "活跃于草坡、林间空地或浅水岸边，视觉敏锐，适合诱鸣伏击。",
    "boar": "喜钻灌木丛、泥泞湿地与密林边缘，嗅觉较强。",
    "croc": "盘踞于浅水岸线、河口与沼泽泥滩，贴近水边分布。",
    "hare": "喜藏于低矮灌木丛与草丛中，受惊后高速窜逃。",
}


def _habit_note_for(code: str, group: str) -> str:
    return SPECIES_HABIT_NOTES.get(code, GROUP_HABIT_DEFAULTS.get(group, "多活动于对应生态区的水源与林缘地带。"))


def _silhouette_group_for(code: str) -> str:
    if code in ("ANKOLE_WATUSI", "SCIMITAR_HORNED_ORYX"):
        return code
    c = code.upper()
    if any(k in c for k in ("BISON", "BUFFALO", "BANTENG", "YAK", "WILDEBEEST", "WATUSI")):
        return "bison"
    if any(k in c for k in ("ELK", "MOOSE", "CARIBOU", "REINDEER")):
        return "elk"
    if any(k in c for k in ("BEAR",)):
        return "bear"
    if any(k in c for k in ("LION", "PUMA", "TIGER", "LEOPARD", "LYNX", "BOBCAT")):
        return "cat"
    if any(k in c for k in ("WOLF", "COYOTE", "FOX", "JACKAL")):
        return "canine"
    if any(k in c for k in ("SHEEP", "GOAT", "IBEX", "MOUFLON", "CHAMOIS", "TAHR")):
        return "sheep"
    if any(k in c for k in ("TURKEY", "DUCK", "GOOSE", "PHEASANT", "GROUSE", "PTARMIGAN", "TEAL", "MALLARD", "PINTAIL", "WIGEON", "CAPERCAILLIE", "QUAIL", "WOODCOCK")):
        return "bird"
    if any(k in c for k in ("BOAR", "PIG", "WARTHOG", "PECCARY")):
        return "boar"
    if any(k in c for k in ("CROCODILE", "ALLIGATOR")):
        return "croc"
    if any(k in c for k in ("HARE", "RABBIT")):
        return "hare"
    return "deer"


@lru_cache(maxsize=1)
def _load_fur_tables() -> dict[str, dict]:
    p = paths.package_data_dir() / "fur_tables.json"
    try:
        raw = json.loads(p.read_text(encoding="utf-8")).get("species", {})
    except (OSError, ValueError):
        return {}
    by_norm: dict[str, dict] = {}
    for sp_name, table in raw.items():
        norm = fur_gallery.normalize(sp_name)
        by_norm[norm] = table
        alias = fur_gallery.ANIMAL_ALIASES.get(norm)
        if alias:
            by_norm[fur_gallery.normalize(alias)] = table
    return by_norm


@lru_cache(maxsize=1)
def _g1_furs_by_animal_id() -> dict[int, list[tuple[str, list[str]]]]:
    """Return {companion_animal_id: [(fur_en_name, [webp_stem, ...]), ...]} for all Great One / Fabled furs."""
    data_dir = paths.package_data_dir()
    try:
        furs = json.loads((data_dir / "companion_furs.json").read_text(encoding="utf-8"))
        imgs = json.loads((data_dir / "companion_animalsfursimages.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    fabled_names: dict[int, str] = {}
    for f in furs:
        raw = str(f.get("NAME") or "")
        code = raw.split(":", 1)[-1]
        if "FABLED" in code.upper() or "GREAT_ONE" in code.upper():
            fabled_names[int(f["ID"])] = " ".join(w.capitalize() for w in code.split("_"))
    out: dict[int, list[tuple[str, list[str]]]] = {}
    for rec in imgs:
        fid = rec.get("FUR_ID")
        aid = rec.get("ANIMAL_ID")
        if fid not in fabled_names or aid is None:
            continue
        variants = rec.get("IMAGES") or {}
        stems = list(variants.get("MALE") or variants.get("FEMALE") or [])
        out.setdefault(int(aid), []).append((fabled_names[fid], stems))
    return out


_FUR_TABLE_ALIASES: dict[str, str] = {
    "merriamturkey": "turkey",
    "woodlandcaribou": "caribou2",
}


def _build_furs_for(
    en_name: str,
    code: str,
    gallery_dir: Path | None,
    reserve_hint: int | None,
    animal_id: int | None = None,
) -> tuple[FurEntry, ...]:
    tables = _load_fur_tables()
    norm_key = fur_gallery.normalize(en_name)
    code_key = fur_gallery.normalize(code)
    table = (
        tables.get(norm_key)
        or tables.get(code_key)
        or tables.get(_FUR_TABLE_ALIASES.get(norm_key, ""))
        or tables.get(_FUR_TABLE_ALIASES.get(code_key, ""))
    )
    merged: dict[str, dict] = {}
    if isinstance(table, dict):
        for g_code, g_label in (("1", "male"), ("2", "female")):
            bucket = table.get(g_code)
            if not isinstance(bucket, dict):
                continue
            total = float(bucket.get("total") or 0)
            if total <= 0:
                continue
            for fur_name, weight in bucket.get("entries", []) or []:
                pct = (float(weight) / total) * 100.0
                rec = merged.get(fur_name)
                if rec is None:
                    merged[fur_name] = {"pcts": [pct], "genders": {g_label}}
                else:
                    rec["pcts"].append(pct)
                    rec["genders"].add(g_label)

    entries: list[FurEntry] = []
    seen_en: set[str] = set()
    for fur_name, info in merged.items():
        seen_en.add(fur_name.lower())
        avg_pct = sum(info["pcts"]) / len(info["pcts"])
        genders = info["genders"]
        gender = "both" if len(genders) == 2 else next(iter(genders))
        rarity_zh, rarity_key = _classify_rarity(fur_name, avg_pct)
        img_path = None
        imgs = fur_gallery.local_images(gallery_dir, en_name, fur_name, "male" if "male" in genders else "female", reserve_hint)
        if not imgs and "female" in genders:
            imgs = fur_gallery.local_images(gallery_dir, en_name, fur_name, "female", reserve_hint)
        if imgs:
            img_path = imgs[0]
        entries.append(FurEntry(
            en_name=fur_name,
            zh_name=_translate_fur(fur_name),
            gender=gender,
            probability_pct=round(avg_pct, 3),
            rarity_zh=rarity_zh,
            rarity_key=rarity_key,
            image_path=img_path,
        ))

    # Append Great One / Fabled rare furs with local .webp images
    if animal_id is not None:
        for g1_name, stems in _g1_furs_by_animal_id().get(animal_id, []):
            if g1_name.lower() in seen_en:
                continue
            seen_en.add(g1_name.lower())
            photos = fur_gallery.matching_files(gallery_dir, (f"{stem}.webp" for stem in stems))
            img_path = photos[0] if photos else None
            entries.append(FurEntry(
                en_name=g1_name,
                zh_name=_translate_fur(g1_name),
                gender="male",
                probability_pct=0.0,
                rarity_zh="传奇 G1",
                rarity_key="great_one",
                image_path=img_path,
            ))

    tier_order = {"great_one": 0, "very_rare": 1, "rare": 2, "uncommon": 3, "common": 4}
    entries.sort(key=lambda e: (tier_order.get(e.rarity_key, 9), e.probability_pct, e.en_name))
    return tuple(entries)


@lru_cache(maxsize=1)
def all_species() -> list[SpeciesInfo]:
    data_dir = paths.package_data_dir()
    raw_list = json.loads((data_dir / "companion_animals.json").read_text(encoding="utf-8"))
    gallery_dir = paths.find_fur_gallery_dir()
    out: list[SpeciesInfo] = []
    for item in raw_list:
        raw_name = str(item.get("NAME") or "")
        code = raw_name.split(":", 1)[-1].strip().upper()
        if not code:
            continue
        en_name = _title_from_code(code)
        zh_name = SPECIES_ZH.get(code, en_name)
        game_reserves = tuple(
            COMPANION_TO_GAME_RESERVE[r]
            for r in (item.get("RESERVES") or [])
            if r in COMPANION_TO_GAME_RESERVE
        )
        reserve_hint = game_reserves[0] if game_reserves else None
        callers = tuple(
            CALLER_NAMES_ZH.get(c, f"诱鸣器 #{c}")
            for c in (item.get("CALLERS") or [])
        )
        sched = tuple(DEFAULT_SCHEDULES.get(code, FALLBACK_SCHEDULE))
        animal_id = int(item["ID"]) if isinstance(item.get("ID"), int) else None
        furs = _build_furs_for(en_name, code, gallery_dir, reserve_hint, animal_id=animal_id)
        sil_group = _silhouette_group_for(code)
        out.append(SpeciesInfo(
            code=code,
            en_name=en_name,
            zh_name=zh_name,
            latin=str(item.get("LATIN") or ""),
            animal_class=int(item.get("LEVEL") or 1),
            max_difficulty=int(item.get("DIFFICULTY") or 5),
            min_weight=float(item.get("MIN_WEIGHT_FEMALE") or item.get("MIN_WEIGHT_MALE") or 0.0),
            max_weight=float(item.get("MAX_WEIGHT_MALE") or item.get("MAX_WEIGHT_FEMALE") or 0.0),
            silver=float(item.get("TROPHY_SILVER") or 0.0),
            gold=float(item.get("TROPHY_GOLD") or 0.0),
            diamond=float(item.get("TROPHY_DIAMOND") or 0.0),
            sense_sight=int(item.get("SENSE_SIGHT") or 3),
            sense_hearing=int(item.get("SENSE_HEARING") or 3),
            sense_smell=int(item.get("SENSE_SMELL") or 3),
            callers_zh=callers or ("无专用诱鸣器（视觉/伏击）",),
            reserve_ids=game_reserves,
            schedule=sched,
            silhouette_group=sil_group,
            habit_note=_habit_note_for(code, sil_group),
            furs=furs,
        ))
    return out


def species_for_reserve(reserve_id: int) -> list[SpeciesInfo]:
    roster = [s for s in all_species() if reserve_id in s.reserve_ids]
    # Sort descending by animal class (big game like Bison/Elk first, matching hunting priority)
    roster.sort(key=lambda s: (-s.animal_class, s.zh_name))
    return roster


def activity_at_hour(sp: SpeciesInfo, hour: float) -> str:
    """Return 'drink' | 'feed' | 'rest' for species at given 24h hour."""
    h = hour % 24.0
    for start, end, kind in sp.schedule:
        if start <= h < end:
            return kind
    return "rest"


def synthetic_habitat_zones(reserve_id: int, sp: SpeciesInfo) -> list[dict]:
    """Deterministic reserve habitat zone anchors (normalized u, v in 0.12..0.88)
    for Drink/Feed/Rest visualization when player hasn't discovered zones yet.
    Strictly static field-guide reference data (zero live animal reading).
    """
    seed = sum(ord(c) * (i + 1) for i, c in enumerate(sp.code)) + reserve_id * 131
    zones: list[dict] = []
    # 5 drink (lakes/rivers), 5 feed (meadows), 4 rest (forest/ridges)
    spec = [("drink", 5), ("feed", 5), ("rest", 4)]
    idx = 0
    for kind, count in spec:
        for j in range(count):
            idx += 1
            h1 = ((seed * 1103515245 + idx * 12345 + j * 7919) >> 8) & 0xFFFF
            h2 = ((h1 * 214013 + idx * 2531011 + 9973) >> 8) & 0xFFFF
            u = 0.14 + (h1 / 65535.0) * 0.72
            v = 0.14 + (h2 / 65535.0) * 0.72
            zones.append({"u": u, "v": v, "kind": kind, "discovered": False})
    return zones


# Crisp game-style silhouette polygons in normalized 0..100 coordinates
_SILHOUETTE_POLYGONS: dict[str, list[tuple[float, float]]] = {
    "SCIMITAR_HORNED_ORYX": [
        (3,47),(8,40),(20,38),(46,40),(57,37),(68,18),(63,10),(74,15),
        (77,14),(65,8),(45,3),(20,3),(42,1),(63,4),(77,10),(81,15),
        (86,15),(96,26),(94,30),(81,27),(76,33),(72,50),(66,59),
        (63,60),(65,91),(61,91),(56,62),(52,68),(50,91),(46,91),
        (47,63),(35,65),(22,60),(18,72),(23,91),(19,91),(12,72),
        (13,62),(8,72),(6,91),(2,91),(3,70),(7,58),(6,49),(1,67)],
    "ANKOLE_WATUSI": [
        (2,4),(7,20),(15,30),(28,35),(40,34),(46,36),(54,36),(60,34),
        (72,35),(85,30),(93,20),(98,4),(98,23),(92,36),(82,44),(68,48),
        (70,51),(86,48),(80,56),(68,59),(66,68),(60,75),(61,88),(55,94),
        (45,94),(39,88),(40,75),(34,68),(32,59),(20,56),(14,48),(30,51),
        (32,48),(18,44),(8,36),(2,23)],
    "bison": [
        (18, 72), (16, 56), (22, 42), (32, 32), (48, 28), (64, 30), (74, 36),
        (82, 42), (86, 50), (80, 56), (72, 58), (70, 74), (63, 74), (62, 60),
        (42, 60), (40, 74), (33, 74), (32, 62), (24, 64), (22, 74),
    ],
    "elk": [
        (20, 76), (22, 54), (34, 46), (54, 44), (64, 34), (68, 22), (60, 14),
        (68, 16), (74, 12), (76, 20), (84, 24), (78, 30), (74, 42), (72, 58),
        (68, 76), (62, 76), (60, 58), (38, 58), (34, 76), (28, 76),
    ],
    "deer": [
        (22, 76), (24, 54), (36, 48), (56, 46), (66, 36), (70, 24), (66, 16),
        (72, 20), (78, 16), (76, 26), (84, 30), (78, 34), (72, 46), (68, 76),
        (62, 76), (60, 58), (38, 58), (34, 76), (28, 76),
    ],
    "bear": [
        (16, 72), (18, 52), (28, 38), (46, 34), (64, 36), (76, 40), (84, 46),
        (82, 54), (74, 58), (72, 74), (62, 74), (60, 62), (42, 62), (38, 74),
        (28, 74), (26, 62),
    ],
    "cat": [
        (14, 62), (22, 50), (36, 46), (58, 44), (70, 38), (78, 36), (84, 42),
        (78, 48), (72, 54), (70, 74), (64, 74), (62, 58), (38, 58), (34, 74),
        (28, 74), (26, 58), (18, 66),
    ],
    "canine": [
        (16, 60), (26, 48), (42, 46), (60, 44), (70, 32), (74, 24), (78, 32),
        (86, 36), (80, 42), (72, 48), (70, 74), (64, 74), (62, 58), (38, 58),
        (34, 74), (28, 74), (26, 56),
    ],
    "sheep": [
        (22, 74), (22, 52), (32, 44), (56, 42), (66, 34), (72, 26), (64, 24),
        (60, 30), (70, 36), (82, 40), (76, 46), (70, 54), (68, 74), (60, 74),
        (58, 58), (38, 58), (34, 74), (28, 74),
    ],
    "bird": [
        (16, 58), (24, 38), (38, 34), (52, 42), (64, 46), (72, 30), (78, 28),
        (84, 32), (78, 36), (72, 56), (60, 66), (56, 78), (50, 78), (50, 66),
        (34, 64),
    ],
    "boar": [
        (18, 66), (20, 48), (34, 38), (56, 38), (74, 44), (86, 52), (84, 58),
        (74, 60), (70, 74), (62, 74), (60, 62), (38, 62), (34, 74), (26, 74),
    ],
    "croc": [
        (10, 56), (26, 50), (46, 48), (68, 48), (88, 52), (88, 58), (70, 60),
        (64, 66), (58, 60), (36, 60), (30, 66), (24, 58),
    ],
    "hare": [
        (24, 70), (26, 52), (40, 44), (58, 46), (68, 34), (68, 18), (74, 28),
        (80, 38), (76, 48), (68, 58), (64, 72), (48, 72), (40, 66), (30, 72),
    ],
}


def _hex_points(cx: float, cy: float, radius: float) -> list[tuple[float, float]]:
    # Pointy-top regular hexagon matching COTW in-game species class emblems
    return [
        (cx + radius * math.cos(math.radians(60 * i - 90)), cy + radius * math.sin(math.radians(60 * i - 90)))
        for i in range(6)
    ]


@lru_cache(maxsize=128)
def render_silhouette_badge(group: str, size: int = 62, animal_class: int | None = None, portrait: Path | None = None) -> Image.Image:
    """Render a COTW-authentic hexagonal weathered-silver species emblem with class number."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    cx, cy = s * 0.48, s * 0.48
    outer_r = s * 0.45
    inner_r = s * 0.37

    # Outer weathered silver-grey hexagon
    draw.polygon(_hex_points(cx, cy, outer_r), fill=(198, 204, 198, 255), outline=(92, 98, 94, 255))
    # Inner dark charcoal hexagon
    draw.polygon(_hex_points(cx, cy, inner_r), fill=(18, 20, 19, 255))

    # Crisp light-grey species silhouette centered inside the hex
    poly = _SILHOUETTE_POLYGONS.get(group, _SILHOUETTE_POLYGONS["deer"])
    box = inner_r * 1.48
    ox = cx - box / 2
    oy = cy - box / 2
    pts = [(ox + x * box / 100.0, oy + y * box / 100.0) for x, y in poly]
    mask = None
    if portrait:
        try:
            with Image.open(portrait) as raw:
                alpha = raw.convert("RGBA").getchannel("A")
                alpha = alpha.point(lambda a: min(255, max(0, (a-80)*2)))
                if alpha.getbbox() and alpha.getextrema()[0] == 0:
                    mask = alpha.crop(alpha.getbbox())
                    mask.thumbnail((int(s*.58), int(s*.49)), Image.Resampling.LANCZOS)
        except OSError:
            pass
    if mask is None:
        draw.polygon(pts, fill=(242, 240, 222, 255))
        if group == "ANKOLE_WATUSI":
            for x in (38, 62):
                draw.ellipse((ox+x*box/100-5, oy+.55*box, ox+x*box/100+5, oy+.60*box), fill="#171918")
                draw.ellipse((ox+(46 if x==38 else 54)*box/100-3, oy+.81*box,
                              ox+(46 if x==38 else 54)*box/100+3, oy+.86*box), fill="#171918")
    else:
        img.paste((248, 244, 224, 255), (round(cx-mask.width/2), round(cy-mask.height/2)), mask)

    # Subtle weathered distress speckles on the outer hex rim (just like in-game icon)
    for i in range(18):
        ang = math.radians(i * 20 + 7)
        rr = inner_r + (outer_r - inner_r) * (0.25 + (i % 3) * 0.25)
        dx = cx + rr * math.cos(ang)
        dy = cy + rr * math.sin(ang)
        draw.ellipse((dx - 2, dy - 2, dx + 2, dy + 2), fill=(58, 62, 60, 140))

    # Bold COTW Class number at bottom-right corner
    if animal_class is not None:
        num_txt = str(animal_class)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", int(s * 0.30))
        except OSError:
            font = ImageFont.load_default()
        tx, ty = int(s * 0.72), int(s * 0.61)
        for ox_s, oy_s in ((-4, 0), (4, 0), (0, -4), (0, 4), (-3, -3), (3, 3), (-3, 3), (3, -3)):
            draw.text((tx + ox_s, ty + oy_s), num_txt, font=font, fill=(14, 16, 15, 255))
        draw.text((tx, ty), num_txt, font=font, fill=(238, 242, 238, 255))

    return img.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=16)
def render_medal_icon(medal_key: str, size: int = 20) -> Image.Image:
    """Render crisp Silver / Gold / Diamond / Great One (G1) medal icons."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx, cy = s / 2, s / 2

    def polygon(color, *pts):
        draw.polygon([(x*s/24, y*s/24) for x,y in pts], fill=color)

    if medal_key in ("silver", "gold"):
        silver = medal_key == "silver"
        dark, base, light = (("#697e96", "#bbcfe2", "#f5fbff") if silver else
                             ("#a06012", "#f3af22", "#fff1a0"))
        polygon("#527daa" if silver else "#c34430", (3,1),(9,1),(16,12),(10,12))
        polygon("#8fcaff" if silver else "#ff7452", (15,1),(21,1),(14,12),(8,12))
        draw.ellipse((s*.18,s*.32,s*.82,s*.96),fill=base,outline=light,width=scale)
        draw.ellipse((s*.26,s*.40,s*.74,s*.88),outline=dark,width=scale)
        polygon(light,(12,10.6),(13.4,13.8),(17,14.2),(14.3,16.6),(15,20),
                (12,18.3),(9,20),(9.7,16.6),(7,14.2),(10.6,13.8))
    elif medal_key == "diamond":
        polygon("#57d6ff",(1,9),(6,3),(18,3),(23,9),(12,22))
        polygon("#cefbff",(1,9),(6,3),(9,9))
        polygon("#efffff",(6,3),(18,3),(12,9))
        polygon("#2e82c2",(1,9),(8,9),(12,22))
        polygon("#18a7df",(16,9),(23,9),(12,22))
        polygon("#aaf6ff",(8,9),(16,9),(12,22))
    elif medal_key == "great_one":
        polygon("#ff5675",(1,6),(7,11),(12,2),(17,11),(23,6),(20,17),(4,17))
        polygon("#ffce60",(5,16),(12,3),(19,16))
        polygon("#a61246",(12,8),(15,12),(12,16),(9,12))
        polygon("#ffe89c",(4,18),(20,18),(19,21),(5,21))
        for x,y in ((2,6),(12,3),(22,6)):
            draw.ellipse(((x-1.6)*s/24,(y-1.6)*s/24,(x+1.6)*s/24,(y+1.6)*s/24),fill="#fff1aa")
    else:
        draw.ellipse((s * 0.18, s * 0.18, s * 0.82, s * 0.82), fill=(176, 116, 68, 255), outline=(104, 64, 34, 255), width=scale)

    return img.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=16)
def render_map_landmark_icon(kind: str, size: int = 22) -> Image.Image:
    """Render crisp, unmistakable 4x-supersampled map icons for tent, lookout tower, and outpost."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx = s / 2

    if kind == "tent":
        # Classic A-frame camping tent: green canvas + dark open doorway + crisp dark halo
        # Outer dark shadow halo for readability over any terrain
        draw.polygon(
            [(cx, s * 0.14), (s * 0.90, s * 0.84), (s * 0.10, s * 0.84)],
            fill=(12, 24, 16, 235),
        )
        # Main bright emerald tent body
        draw.polygon(
            [(cx, s * 0.22), (s * 0.83, s * 0.79), (s * 0.17, s * 0.79)],
            fill=(78, 224, 118, 255),
            outline=(235, 255, 240, 255),
        )
        # Center ridge highlight line
        draw.line([(cx, s * 0.22), (cx, s * 0.48)], fill=(230, 255, 236, 255), width=max(2, scale // 2))
        # Dark open V-shaped doorway flap at bottom center
        draw.polygon(
            [(cx, s * 0.45), (s * 0.64, s * 0.79), (s * 0.36, s * 0.79)],
            fill=(18, 36, 24, 255),
        )
        # Ground baseline
        draw.line([(s * 0.12, s * 0.82), (s * 0.88, s * 0.82)], fill=(210, 255, 220, 230), width=max(2, scale // 2))

    elif kind == "lookout":
        # Classic fire-watch lookout tower: pitched roof + cabin window + X-braced tall stilt legs
        # Subtle dark backing for contrast
        draw.polygon(
            [(cx, s * 0.06), (s * 0.84, s * 0.30), (s * 0.76, s * 0.92), (s * 0.24, s * 0.92), (s * 0.16, s * 0.30)],
            fill=(10, 24, 36, 210),
        )
        # Pitched roof
        draw.polygon(
            [(cx, s * 0.10), (s * 0.82, s * 0.28), (s * 0.18, s * 0.28)],
            fill=(130, 220, 255, 255),
            outline=(235, 250, 255, 255),
        )
        # Observation cabin box + dark panoramic window
        draw.rectangle((s * 0.28, s * 0.28, s * 0.72, s * 0.48), fill=(96, 198, 248, 255), outline=(235, 250, 255, 255), width=max(2, scale // 2))
        draw.rectangle((s * 0.35, s * 0.33, s * 0.65, s * 0.43), fill=(14, 32, 46, 255))
        # Tall stilt legs + X-bracing
        w_leg = max(3, int(scale * 0.9))
        draw.line([(s * 0.34, s * 0.48), (s * 0.24, s * 0.88)], fill=(140, 224, 255, 255), width=w_leg)
        draw.line([(s * 0.66, s * 0.48), (s * 0.76, s * 0.88)], fill=(140, 224, 255, 255), width=w_leg)
        draw.line([(s * 0.32, s * 0.56), (s * 0.72, s * 0.82)], fill=(140, 224, 255, 240), width=max(2, scale // 2))
        draw.line([(s * 0.68, s * 0.56), (s * 0.28, s * 0.82)], fill=(140, 224, 255, 240), width=max(2, scale // 2))
        draw.line([(s * 0.28, s * 0.68), (s * 0.72, s * 0.68)], fill=(210, 242, 255, 230), width=max(2, scale // 2))

    else:
        # Classic hunting outpost lodge cabin: pitched roof + chimney + doorway
        # Chimney
        draw.rectangle((s * 0.64, s * 0.16, s * 0.76, s * 0.40), fill=(210, 154, 72, 255), outline=(28, 20, 8, 255), width=max(2, scale // 2))
        # Dark backing
        draw.polygon(
            [(cx, s * 0.12), (s * 0.88, s * 0.46), (s * 0.80, s * 0.46), (s * 0.80, s * 0.86), (s * 0.20, s * 0.86), (s * 0.20, s * 0.46), (s * 0.12, s * 0.46)],
            fill=(24, 18, 8, 235),
        )
        # Cabin walls
        draw.rectangle((s * 0.25, s * 0.44, s * 0.75, s * 0.82), fill=(242, 196, 104, 255), outline=(255, 240, 196, 255), width=max(2, scale // 2))
        # Pitched roof
        draw.polygon(
            [(cx, s * 0.17), (s * 0.84, s * 0.47), (s * 0.16, s * 0.47)],
            fill=(228, 166, 62, 255),
            outline=(255, 242, 204, 255),
        )
        # Doorway
        draw.rectangle((s * 0.42, s * 0.58, s * 0.58, s * 0.82), fill=(42, 28, 12, 255))

    return img.resize((size, size), Image.Resampling.LANCZOS)
