"""Address and store name normalization module."""

import re
from typing import Dict, List, Optional, Set, Tuple

from config import ALPHA_CODE_NETWORKS, PAD_3DIGIT_CODE_NETWORKS

# Organizational legal forms and generic chain/payment noise words to remove from store names
LEGAL_FORMS = {
    'ооо', 'ип', 'зао', 'оао', 'ао', 'пао', 'тд', 'тк', 'маг', 'магазин',
    'см', 'с/м', 'супермаркет', 'гипермаркет', 'дискаунтер', 'универсам',
    'гастроном', 'бузоо', 'црб', 'чп', 'лтд', 'ltd', 'ссив', 'тт',
    'флп', 'фл', 'спд', 'ртт', 'нал', 'безнал', 'упд', 'эдо', 'зк',
    'закрытые', 'закрыт', 'закрыта', 'долг', 'предоплата',
}

# Regional adjectives, republic names, and regional abbreviations of Russia
# Excluded in fallback street parsing, while preserved inside explicit street patterns (e.g. 'ул. Московская')
REGION_ADJECTIVES = {
    # Областные и краевые прилагательные
    'амурская', 'архангельская', 'астрахангельская', 'астраханская',
    'белгородская', 'брянская', 'владимирская', 'волгоградская', 'вологодская',
    'воронежская', 'еврейская', 'запорожская', 'ивановская', 'иркутская',
    'калининградская', 'калужская', 'кемеровская', 'кировская', 'костромская',
    'курганская', 'курская', 'ленинградская', 'липецкая', 'магаданская',
    'московская', 'мурманская', 'нижегородская', 'новгородская', 'новосибирская',
    'омская', 'оренбургская', 'орловская', 'пензенская', 'петербургская',
    'псковская', 'ростовская', 'рязанская', 'самарская', 'саратовская',
    'сахалинская', 'свердловская', 'смоленская', 'тамбовская', 'тверская',
    'томская', 'тульская', 'тюменская', 'ульяновская', 'херсонская',
    'челябинская', 'ярославская',
    'алтайский', 'забайкальский', 'камчатский', 'краснодарский', 'красноярский',
    'пермский', 'приморский', 'ставропольский', 'хабаровский',
    'ненецкий', 'ханты', 'мансийский', 'чукотский', 'ямало',
    # Республики, ДНР/ЛНР, автономные округа и их устоявшиеся формы/аббревиатуры
    'адыгея', 'адыгейская', 'алтай', 'башкортостан', 'башкирия', 'башкирская',
    'бурятия', 'бурятская', 'дагестан', 'дагестанская', 'донецкая', 'днр',
    'ингушетия', 'ингушская', 'кабардино', 'балкарская', 'балкария', 'кбр',
    'калмыкия', 'калмыцкая', 'карачаево', 'черкесская', 'черкесия', 'кчр',
    'карелия', 'карельская', 'коми', 'крым', 'крымская', 'кузбасс',
    'луганская', 'лнр', 'марий', 'марийская', 'эл', 'рмэ',
    'мордовия', 'мордовская', 'саха', 'якутия', 'якутская',
    'северная', 'осетия', 'осетинская', 'алания', 'рсо',
    'татарстан', 'татарская', 'тува', 'тувинская', 'тыва',
    'удмуртия', 'удмуртская', 'хакасия', 'хакасская',
    'чечня', 'чеченская', 'чувашия', 'чувашская', 'чуваш',
    'югра', 'чукотка',
    'рб', 'рд', 'ри', 'рк', 'рт', 'ур', 'чр', 'еао', 'нао', 'хмао', 'чао', 'янао',
}
REGION_ADMIN_UNITS = {
    'область', 'области', 'обл', 'край', 'края',
    'респ', 'республика', 'республики',
    'ао', 'мо', 'ло', 'го', 'мр', 'рф',
    'автономная', 'автономный', 'автономного', 'авт',
    'район', 'района', 'рн', 'р-н', 'р-он',
    'округ', 'округа', 'городской', 'городское', 'городского',
    'муниципальный', 'муниципальное', 'муниципального',
    'сельский', 'сельское', 'сельского', 'поселение', 'поселения',
    'внутригородская', 'внутригородской', 'образование',
    'российская', 'российской', 'россия', 'федерация', 'федерации',
}
REGION_WORDS = REGION_ADJECTIVES | REGION_ADMIN_UNITS

# Stop words in address parsing
ADDRESS_STOP_WORDS = REGION_WORDS | {
    'г', 'город', 'пгт', 'рп', 'гп', 'сп', 'п', 'поселок', 'пос', 'д', 'деревня',
    'с', 'село', 'ст', 'станица', 'х', 'хутор', 'с/с', 'с/совет',
    'ул', 'улица', 'пркт', 'пр-кт', 'пр-т', 'просп', 'проспект', 'пр', 'пр-д', 'проезд',
    'пер-к', 'пер', 'переулок', 'бул', 'б-р', 'бульвар', 'ш', 'шоссе', 'наб', 'набережная',
    'пл', 'площадь', 'тракт', 'линия', 'аллея', 'туп', 'тупик', 'кв-л', 'квартал',
    'мкр', 'микрорайон', 'автодорога', 'а/д', 'территория', 'тер', 'км', 'километр',
    'дом', 'кв', 'пом', 'стр', 'корп', 'здание', 'зд', 'корпус', 'строение',
    'литера', 'лит', 'помещение', 'комн', 'оф', 'офис', 'эт', 'этаж',
    'ссив', 'дискаунтер', 'гипермаркет', 'супермаркет', 'индекс',
}

EXPLICIT_STREET_STOP_WORDS = (ADDRESS_STOP_WORDS - REGION_ADJECTIVES) | {'маг', 'магазин', 'ртт'}

MAJOR_CITIES = {
    'москва', 'санкт-петербург', 'петербург', 'севастополь',
    'новосибирск', 'екатеринбург', 'казань', 'нижний новгород', 'челябинск',
    'красноярск', 'самара', 'уфа', 'ростов-на-дону', 'краснодар', 'омск',
    'воронеж', 'пермь', 'волгоград', 'саратов', 'тюмень', 'тольятти',
    'барнаул', 'ижевск', 'хабаровск', 'ульяновск', 'иркутск', 'ярославль',
    'владивосток', 'махачкала', 'томск', 'оренбург', 'кемерово', 'новокузнецк',
    'рязань', 'астрахань', 'набережные челны', 'пенза', 'липецк', 'киров',
    'чебоксары', 'тула', 'калининград', 'курск', 'сочи', 'ставрополь',
    'улан-удэ', 'тверь', 'магнитогорск', 'иваново', 'брянск', 'белгород',
    'сургут', 'владимир', 'чита', 'архангельск', 'калуга', 'смоленск',
    'волжский', 'саранск', 'череповец', 'курган', 'подольск', 'вологда',
    'орел', 'орёл',
}

STREET_TYPES = (
    r'(?:улица|ул|проспект|просп|пр-кт|пр-т|пр-д|проезд|пр|переулок|пер-к|пер|'
    r'бульвар(?!\s+(?:ул|улица)\b)|бул|б-р|шоссе|ш|'
    r'набережная(?!\s+(?:ул|улица|пер-к|пер|переулок|пр-кт|пр-т|проспект|просп)\b)|наб|'
    r'площадь(?!\s+(?:ул|улица)\b)|пл|аллея(?!\s+(?:ул|улица)\b)|тракт|тупик|туп|автодорога|а/д)'
)

_STREET_INITIALS = r'(?:[а-яa-z]{1,2}\.\s*){1,2}'

STREET_PATTERNS = [
    rf'\b{STREET_TYPES}(?:\.\s*|\s+)((?:{_STREET_INITIALS})?[а-яa-z0-9\-_]+(?:\s+(?:{_STREET_INITIALS}|[а-яa-z0-9\-_]+)){{0,2}})',
    rf'((?:{_STREET_INITIALS})?[а-яa-z0-9\-_]+(?:\s+(?:{_STREET_INITIALS}|[а-яa-z0-9\-_]+)){{0,2}})(?:[,\s]+|(?<=\.))\b{STREET_TYPES}(?:\.|\b)',
]

# Stop-words that can legitimately be standalone street names inside an explicit street pattern
NAMED_STOPWORD_STREETS = {
    'набережная', 'российская', 'россия', 'микрорайон',
    'городская', 'городской', 'окружная', 'окружной',
    'районная', 'районный', 'сельская', 'сельский',
    'областная', 'краевая', 'республиканская', 'федеральная',
    'площадь', 'линия', 'квартал', 'бульвар', 'бульварная', 'аллея', 'тракт',
}

_NUM_UNIT_CANON = {
    'линия': 'линия',
    'квартал': 'квартал', 'кв-л': 'квартал', 'квл': 'квартал',
    'мкр': 'мкр', 'мкр-н': 'мкр', 'микрорайон': 'мкр',
    'пер': 'пер', 'переулок': 'пер',
    'пр-д': 'пр-д', 'проезд': 'пр-д',
    'ул': 'ул', 'улица': 'ул',
}

# Mapping Cyrillic lookalikes to Latin for store codes
CYR_TO_LAT = str.maketrans('АВЕКМНОРСТУХ', 'ABEKMHOPCTYX')

# ---------------------------------------------------------------------------
# Pre-compiled regular expressions (avoids Python 512-slot re cache thrashing)
# ---------------------------------------------------------------------------
_WS_RE = re.compile(r'[\s\u00a0\u202f]+')
_WORD_RE = re.compile(r'[а-яa-z0-9_]+')
_ALNUM_WORD_RE = re.compile(r'[а-яa-z0-9]+')
_CYR_WORD_RE = re.compile(r'[а-я]+')
_HAS_LETTER_RE = re.compile(r'[а-яa-z]')

_KM_RE1 = re.compile(
    r'(?:^|[,\s(])(\d+)[- ]*(?:й|ой|ий|ый|ая)?\s*(?:\([^)]*\)\s*)?(?:км|километр)\b',
    re.IGNORECASE,
)
_KM_RE2 = re.compile(r'\b(?:км|километр)\.?\s*(\d+)\b', re.IGNORECASE)
_KM_MASK_RE = re.compile(
    r'(?:^|[,\s(])\d+[- ]*(?:й|ой|ий|ый|ая)?\s*(?:\([^)]*\)\s*)?(?:км|километр)\b|\b(?:км|километр)\.?\s*\d+\b',
    re.IGNORECASE,
)

# House extraction regexes
_HOUSE_BN_RE = re.compile(r'\b(?:б\s*[/\\.]\s*н|без\s+номера|n\s*[/\\.]\s*a)\b')
_POSTAL_RE = re.compile(r'\b\d{6}\b')
# Russian 10/11-digit phone numbers (e.g. +7 964 006-75-95, 89640067595, 8-928-859-08-27, 0508713623)
_PHONE_RE = re.compile(
    r'(?<!\d)(?:(?:\+7|8|7)[\s\-\(\)]*)?9\d{2}[\s\-\)\(]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)'
    r'|\bтел\.?\s*[:\-]?\s*[\+\d][\d\-\s\(\)]{6,15}\b'
)
_GLUED_ID_RE = re.compile(r'_\d{4,}\b')
_DOUBLE_SLASH_RE = re.compile(r'/{2,}|\\{2,}')
_TRAILING_GLN_RE = re.compile(r'\s*[/\\]\s*\d{5,}\b.*$')
_QUOTED_LIT_RE = re.compile(r'(\d)\s*["\'«„“]([а-яa-z])["\'»“”]')
_QUOTED_KORP_LIT_RE = re.compile(
    r'(\b(?:к|корп|корпус|стр|строение|лит|литера)\.?)\s*["\'«„“]([а-яa-z])["\'»“”]'
)
_TRAILING_PAREN_RE = re.compile(r'[\s,]*\([а-яa-z0-9\s\.\-]+\)\s*$')
# CSV/comma-separated litera right after house number: '74, а,' or '1, б,' (skipping 'к'/'с'/'д'/'п'/'г')
_COMMA_LIT_RE = re.compile(r'(\d+)\s*,\s*(?!к\b|с\b|д\b|п\b|г\b)([а-яa-z])(?=\s*(?:,|$))')
# Standard 1C/KLADR CSV export ending '<street>,<house>,,<apt>' (empty korpus + trailing apt number)
_CSV_APT_TAIL_RE = re.compile(
    rf'(\b(?:{STREET_TYPES}|мкр|кв-л|линия)\.?\s*,\s*\d+[а-яa-z]?(?:\s*[/\\]\s*\d{{1,4}})?)\s*,,\s*\d+\s*$'
)
# Standard 1C/KLADR CSV export ending '<street>, <house>, <korpus>,' (e.g. 'Горького ул, 97, 1,' -> '97 корп 1')
_CSV_KORP_TAIL_RE = re.compile(
    rf'(\b(?:{STREET_TYPES}|мкр|кв-л|линия)\.?\s*,\s*\d+[а-яa-z]?)\s*,\s*(\d{{1,3}}[а-яa-z]?)\s*,\s*$'
)
# Leading-comma 1C/KLADR CSV exports without explicit street type (e.g. ',,,,Якутск,,Курашова,29,2,')
_CSV_LEAD_APT_TAIL_RE = re.compile(
    r'^(,(?:[^,]*,){4,}\s*[а-яa-z\-]{3,}\s*,\s*\d+[а-яa-z]?(?:\s*[/\\]\s*\d{1,4})?)\s*,,\s*\d+\s*$'
)
_CSV_LEAD_KORP_TAIL_RE = re.compile(
    r'^(,(?:[^,]*,){4,}\s*[а-яa-z\-]{3,}\s*,\s*\d+[а-яa-z]?)\s*,\s*(\d{1,2}[а-яa-z]?)\s*,\s*$'
)
_UNIT_SPLIT_RE = re.compile(
    r'\b(?:кв(?!-л)(?![^,]*,\s*(?:дом|д|зд|здание)\.?\s*(?:№\s*)?\d)|'
    r'квартира|пом|помещение|комн|оф|офис|эт|этаж|место|контейнер|бутик|павильон|пав|секция)\b'
)
# Trailing unit/office suffix after a slash house fraction (e.g. '23/1-2' -> '23/1', '8/2-3' -> '8/2')
_SLASH_UNIT_TAIL_RE = re.compile(r'(\b\d{1,4}[а-яa-z]?\s*[/\\]\s*\d{1,4}[а-яa-z]?)\s*-\s*\d{1,4}\b')
# Raw-case street prefix / glued house pre-normalization (e.g. 'улМира', 'улС оветская', 'ул Макаренко18/1')
_GLUED_UL_SPLIT_RE = re.compile(r'(?<![А-ЯЁа-яё])ул([А-ЯЁ])\s+([а-яё]{3,})')
_GLUED_ST_PREFIX_RE = re.compile(r'(?<![А-ЯЁа-яё])(ул|пер|пл|пр)([А-ЯЁ][а-яё]{2,})')
_GLUED_WORD_HOUSE_RE = re.compile(
    rf'(\b(?:{STREET_TYPES})\.?\s+[а-я]{{4,}}|\b(?:вблизи|дома))(\d{{1,3}}(?!\d)(?:[/\\]\d{{1,4}}(?!\d))?[а-я]?(?![а-я]))'
)
_BYVSH_STREET_RE = re.compile(
    r'\(\s*бывш(?:ая|ий|ее)?\.?\s*(?:(?:ул|улица|пр|пр-кт|пр-т|пер|переулок|б-р|бул|ш|шоссе|пл)\.?\s*)?'
    r'([а-я0-9\-_]+(?:\s+[а-я0-9\-_]+){0,2})\s*\)'
)
_LIT_GUARD = r'(?!й\b|(?:д|к|с|п)\.?\s*\d)([а-яa-z])(?![а-яa-z]|-[а-яa-z])'
_HOUSE_M1_RE = re.compile(
    r'(?:(?:дом|д|зд|здание)\.?\s*(?:№\s*)?)?'
    rf'(\d+)\s*(?:[-\s]*{_LIT_GUARD})?(?:\s*[/\\-]\s*(\d{{1,4}}(?!\d)(?:[а-яa-z](?![а-яa-z]|-[а-яa-z]))?))?'
    r'(?:[,\s/\\-]+|(?<=\d))'
    r'(?:(?:к|корп|корпус|стр|строение|лит|литера)\.?\s*(\d+(?:[а-яa-z](?![а-яa-z]|-[а-яa-z]))?|[а-яa-z](?![а-яa-z]|-[а-яa-z]))|п\.?\s*(\d+(?:[а-яa-z](?![а-яa-z]|-[а-яa-z]))?))'
)
_HOUSE_M2_RE = re.compile(
    r'\b(?:дом|д|зд|здание|вл|влд|владение|уч|участок|з/у)\.?\s*(?:№\s*)?'
    rf'(\d+)\s*(?:[-\s]*{_LIT_GUARD})?(?:\s*[/\\-]\s*(\d{{1,4}}(?!\d)(?:[а-яa-z](?![а-яa-z]|-[а-яa-z]))?))?'
)
_HOUSE_M3_RE = re.compile(
    rf'\b(?:корпус\s*строение|строение|корпус|корп|стр|к)\.?\s*(?:№\s*)?(\d+)\s*(?:[-\s]*{_LIT_GUARD})?'
)
_DATE_STRIP_RE = re.compile(
    r'\b\d+[- ]*(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря|года|лет(?:ия)?(?:\s+[а-яa-z]+)?)\b',
    re.IGNORECASE,
)
_SHOP_TAIL_SPLIT_RE = re.compile(r'\b(?:ртт|магазин|склад)\b|\bм-н(?=\s*["«„])|\bмаг(?:\.|(?=\s|$|["«„,]))')
_COMMA_KORP_END_RE = re.compile(
    rf'[а-яa-z\.][\s,]+(\d{{1,4}})\s*(?:[-\s]*{_LIT_GUARD})?\s*,\s*(\d{{1,2}})\s*$'
)
_HOUSE_M4_RE = re.compile(
    rf'[, ]+(\d+)\s*(?:[-\s]*{_LIT_GUARD})?(?:\s*[/\\-]\s*(\d{{1,4}}(?!\d)(?:[а-яa-z](?![а-яa-z]|-[а-яa-z]))?))?\s*$'
)
_HOUSE_M5_RE = re.compile(
    r'\b(\d+(?:[а-яa-z](?![а-яa-z]|-[а-яa-z]))?(?:\s*[/\\]\s*\d{1,4}(?!\d)(?:[а-яa-z](?![а-яa-z]|-[а-яa-z]))?)?)\b'
)
_SLASH_SPACE_RE = re.compile(r'\s*[/\\]\s*')
_LEAD_DIGITS_RE = re.compile(r'\d+')

# Corner address patterns (Type A: 'ул. Свободы, 226/Строителей, 12'; Type B: 'ул. Комсомольская/ул. Пушкина 106 Б/1 А')
_CORNER_TYPE_A_RE = re.compile(
    rf'\b{STREET_TYPES}(?:\.\s*|\s+)([а-я0-9\-\.\s]{{3,35}}?)[,\s]+(?:(?:дом|д|зд|здание|стр|вл|влд)\.?\s*(?:№\s*)?)?'
    rf'(\d{{1,4}})\s*(?:[-\s]*{_LIT_GUARD})?\s*/\s*'
    rf'(?:{STREET_TYPES}(?:\.\s*|\s+))?([а-я][а-я0-9\-\.\s]{{2,35}}?)[,\s]+(?:(?:дом|д|зд|здание|стр|вл|влд)\.?\s*(?:№\s*)?)?'
    rf'(\d{{1,4}})\s*(?:[-\s]*{_LIT_GUARD})?(?=$|[\s,;.(])'
)
_CORNER_TYPE_B_RE = re.compile(
    rf'\b{STREET_TYPES}(?:\.\s*|\s+)([а-я][а-я\-\.\s]{{2,30}}?)\s*/\s*'
    rf'(?:{STREET_TYPES}(?:\.\s*|\s+))?([а-я][а-я\-\.\s]{{2,30}}?)[,\s]+(?:(?:дом|д|зд|здание|стр|вл|влд)\.?\s*(?:№\s*)?)?'
    rf'(\d{{1,4}})\s*(?:[-\s]*{_LIT_GUARD})?\s*/\s*(\d{{1,4}})\s*(?:[-\s]*{_LIT_GUARD})?(?=$|[\s,;.(])'
)
_CORNER_STREET_REJECT_WORDS = EXPLICIT_STREET_STOP_WORDS | {
    'магазин', 'маг', 'рынок', 'склад', 'корп', 'стр', 'лит', 'кв',
    'офис', 'пав', 'пом', 'секция', 'блок', 'ряд', 'место', 'база',
}

# Store code extraction regexes
_SC_STRIP_NOISE_RE = re.compile(
    r'\b\d+\s*%\s*(?:п\s*[/\\.]?\s*о)?\b'
    r'|\b\d{2}\.\d{2}\.(?:19|20)\d{2}\b'
    r'|\b(?:дог|договор|адд|тдб|дс|св|инн|огрн|огрнип|кпп)\.?\s*(?:№\s*)?[\d/\-\.]+'
    r'|\b(?:дом|д|зд|здание|вл|влд|уч|кв)\.?\s*№\s*\d+[а-яa-z]?(?:[/\\]\d+)?'
    r'|\bрынок\s*№\s*\d+\b'
    r'|(?<!\d)(?:(?:\+7|8|7)[\s\-\(\)]*)?9\d{2}[\s\-\)\(]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)',
    re.IGNORECASE,
)
_SC_GENERIC_NO_RE = re.compile(
    r'\b(?:гастроном|оптовик|универсам)\s*["\'«»]?\s*№\s*\d{1,2}\b',
    re.IGNORECASE,
)
_SC_LEADING_ID_EXTRACT_RE = re.compile(
    r'^\s*(\d{4,7})(?:\s*[.,_-]+\s*|\s+(?!мелочей\b|год|лет)(?=[а-яa-zА-ЯA-Z"«]))',
    re.IGNORECASE,
)
_SC_NO_RE = re.compile(r'(?:[№#]|\bN\.?)\s*(\d+[а-яa-z0-9]*)', re.IGNORECASE)
_SC_SLASH_CODE_RE = re.compile(r'(?<![0-9])/(\d{2,4})(?=\s+[а-яА-Яa-zA-Z]|\s*$)')
_SC_PAREN_RE = re.compile(r'\(([0-9a-zA-Zа-яА-Я]+)\)')
_SC_PREF_RE = re.compile(
    r'\b(дискаунтер|гипермаркет|супермаркет|магазин|маг|тт|пятерочка|верный|атак(?:\s+ооо)?|чижик|даркстор|x5|х5|дикси|метро|metro|ашан|лента)'
    r'(?:[_ \-]+|(?=\d)|(?<=[а-яА-Я])(?=[A-Za-z]))'
    r'(?:дикси[_ \-]+)?([0-9a-zA-Zа-яА-Я]+)\b',
    re.IGNORECASE,
)
_SC_METRO_CITY_RE = re.compile(r'\b(?:метро|metro)\b[^0-9()]{1,40}\b(\d{1,3})\b', re.IGNORECASE)
_SC_PURE_RE = re.compile(r'^[0-9a-zA-Zа-яА-Я]{1,7}$')
_SC_TRAIL_RE = re.compile(
    r'^([0-9a-zA-Zа-яА-Я]+)[\s_-]+(?:дикси|метро|metro|ашан|лента|пятерочка)\b',
    re.IGNORECASE,
)
_SC_MIXED_RE = re.compile(r'(?:^|[^a-zA-Zа-яА-Я0-9])([a-zA-Zа-яА-Я0-9]{3,6})(?:$|[^a-zA-Zа-яА-Я0-9])')
_SC_BRAND_NUM_RE = re.compile(r'\b([А-ЯA-Z]{3,5})(\d{1,4})\b')
_SC_BRAND_NUM_STOP = {
    'ооо', 'зао', 'оао', 'пао', 'флп', 'спд', 'инн', 'огрн', 'кпп', 'ртт',
    'дом', 'стр', 'корп', 'лит', 'мкр', 'пав', 'сек', 'ряд', 'скл', 'тел',
    'дог', 'ндс', 'упд', 'эдо', 'пер', 'бул', 'наб', 'пос', 'пгт', 'обл', 'респ',
}

# Store name cleaning regexes
_STRIP_LEAD_ACC_ID_RE = re.compile(
    r'^\s*(?:\d{4,7}\s*[.,_-]+\s*|\d{5,7}\s+(?=[а-яa-z])|\d{4}\s+(?!мелочей\b|год|лет)(?=[а-яa-z]))'
)
_GLUED_POSTAL_SPLIT_RE = re.compile(r'(?<=[а-яa-z])(?=\d{6}\b)')
_CLEAN_FIZ_LITSO_RE = re.compile(r'\bфиз\.?\s*лиц[оа]\b')
_CLEAN_RF_RE = re.compile(r'^\s*рф\b[\s,.-]*(?=[а-яa-z0-9])')
_CLEAN_DELIV_RE = re.compile(r'-?\s*адрес\s+доставки(?:_\d+)?')
_CLEAN_PAREN_NOISE_RE = re.compile(
    r'\(\s*(?:нет\s+договора|общий|бонус|зк|закрыт[оаы]?|нал|безнал|долг|упд)\s*\)'
)
_CLEAN_IP_FULL_RE = re.compile(
    r'\bиндивидуальн(?:ый|ого)\s+предпринимател[ья]\b'
    r'|\bфизическ(?:ое|ого)\s+лиц[оа]\s*[-–]?\s*предпринимател[ья]\b'
)
_CLEAN_OOO_FULL_RE = re.compile(r'\bобществ[оа]\s+с\s+ограничен{1,2}ой\s+ответст?венност?[ьию]+\b')
_CLEAN_TD_FULL_RE = re.compile(r'\bторгов(?:ый|ого)\s+дом[а]?\b')
_CLEAN_PCT_PO_RE = re.compile(r'\b\d+\s*%\s*п\s*[/\\.]?\s*о\b')
_CLEAN_PO_RE = re.compile(r'\bп\s*[/\\.]\s*о\b')
_CLEAN_UPD_RASX_RE = re.compile(r'\b\d+\s*упд\s*\+\s*\d+\s*расх\b')
_CLEAN_DAYS_RE = re.compile(r'\b\d+\s*(?:дн(?:ей|я)?|дн)\b(?:\s*\.\s*[а-я](?![а-я]))?')
_CLEAN_PAY_NOISE_RE = re.compile(r'\b(?:нет\s+договора|чек\s+ккм|за\s+наличк[уа]|наличк[уа])\b')
_CLEAN_DOC_NOISE_RE = re.compile(r'\b(?:эл\.?\s*накл\.?|(?:торг|т)[- ]?12)\b')
_CLEAN_INN_RE = re.compile(r'\b(?:инн|огрнип|огрн|кпп|св)\.?\s*[:№]?\s*\d{9,15}\b')
_CLEAN_TEL_RE = re.compile(r'\b(?:т|тел)\.?\s*[:\-]?\s*(?:\+7|8|7)?[\d\-]{7,12}\b')
_CLEAN_QUOTES_RE = re.compile(r'["\'\(\)\[\]«»„“”№#_]')
_CLEAN_INITIALS_RE = re.compile(r'\b[а-яa-z]\s*\.\s*(?:[а-яa-z]\s*\.?(?![а-яa-z]))?')
_CLEAN_KM_RE = re.compile(r'\b\d+[- ]*(?:й|ой|ий|ый|ая)?\s*(?:км|километр)\b', re.IGNORECASE)

# FIO extraction regexes
_FIO_CORP_RE = re.compile(r'\b(?:ооо|зао|оао|пао)\b')
_FIO_INDIV_RE = re.compile(r'\b(?:ип|индивидуальн(?:ый|ого)\s+предпринимател[ья]|флп|фл|спд)\b')
_FIO_DAYS_RE = re.compile(r'\b\d+\s*(?:дн(?:ей|я)?|дн)\b')

# Market stall / unit extraction regexes (e.g. '3 ряд 38 склад', 'склад №33', 'конт. 13-16', 'место 86')
_MARKET_UNIT_GROUPS = {
    'склад': 'склад',
    'ряд': 'ряд',
    'контейнер': 'контейнер', 'конт': 'контейнер',
    'павильон': 'павильон', 'пав': 'павильон',
    'место': 'место',
    'бутик': 'бутик',
    'роллет': 'роллет',
    'секция': 'секция', 'сек': 'секция',
    'блок': 'блок',
}
_MU_WORDS = '|'.join(sorted(_MARKET_UNIT_GROUPS.keys(), key=len, reverse=True))
_MARKET_UNIT_RE = re.compile(
    rf'\b({_MU_WORDS})\.?\s*(?:№\s*)?(\d{{1,4}}(?:\s*[-,]\s*\d{{1,4}})*)\b(?!\s+(?:{_MU_WORDS})\b(?!\.?\s*(?:№\s*)?\d))'
    rf'|\b(\d{{1,4}})(?:-?(?:й|ый|ий|ой))?\s+({_MU_WORDS})\b(?!\.?\s*(?:№\s*\d|\d+\b(?!\s+(?:{_MU_WORDS})\b)))'
)
_NUM_RANGE_RE = re.compile(r'(\d+)\s*-\s*(\d+)')

# Address details regexes
_GO_PREFIX_RE = re.compile(r'\bг\.?\s*о\.?(?=$|[^а-яa-z])')
_PAREN_ADMIN_RE = re.compile(
    r'\(\s*[^)]*\b(?:с/п|с/с|с/о|г/п|с/пос|сельсовет|поселение|р-н|р-он|район)\b[^)]*\)'
)
_PARENS_ANY_RE = re.compile(r'\([^)]*\)')
_ANNIV_RE = re.compile(r'\b(\d+)[- ]*лет(?:ия)?\b')

# Single combined pre-compiled alternation for all 65 MAJOR_CITIES (replaces 65 per-row scans!)
_MAJOR_CITIES_ALT = '|'.join(re.escape(mc) for mc in sorted(MAJOR_CITIES, key=len, reverse=True))
_MAJOR_CITIES_RE = re.compile(rf'(?:^|[^а-яa-z])(?:г\.?\s*)?({_MAJOR_CITIES_ALT})(?=$|[^а-яa-z])')
_MAJOR_CITY_PRE_RE = re.compile(
    rf'\b(?:{STREET_TYPES}|р-н|р\.?\s*н|район|района|м\.?\s*р-н|обл|область|области|край|края|респ|республика|республики|с/п|с/с|с/о|г/п)\.?\s*$'
)
_MAJOR_CITY_G_RE = re.compile(r'\bг\.?\s*$')
_MAJOR_CITY_SUF_RE = re.compile(
    r'^\s+(?:р-н|район|района)\b\s*(?:,|$)|^\s+(?:обл|область|области|край|края|респ|республика|республики|с/п|с/с|с/о|г/п)\b'
)

_SETTLEMENT_PATS = [
    re.compile(r'\b(?:город|поселок|пос|село|деревня|станица|хутор|аул|пгт|рп|гп|сп)(?:\.\s*|\s+)([а-яa-z0-9\-]+)'),
    re.compile(r'(?<![/\\])\b(?:г|п|с|д|х|ст|ст-ца)\.(?![/\\])[\s]*([а-яa-z0-9\-]+)'),
    re.compile(r'(?<![/\\])\b(?:г|п|с|д|х|ст|ст-ца)\s+([а-яa-z0-9\-]+)'),
    re.compile(r'\b([а-яa-z0-9\-]+)\s+(?:г|п|с|д|пгт|рп|гп|сп|аул|ст-ца)\b(?![/\\]|\.\s*[а-яa-z]|\.?[\s]*(?:№\s*)?\d)'),
]
# Lowercase-only 'а.' (аул) matched on raw address so uppercase person initials ('А.Миттова', 'А.Невского') never trigger
_AUL_SHORT_ORIG_RE = re.compile(r'(?:^|[,;]\s*)а\.\s*([А-ЯЁа-яё][А-ЯЁа-яё0-9\-]+)')
_CITY_HYPHEN_WORD_RE = re.compile(r'[а-яa-z0-9]+(?:-[а-яa-z0-9]+)*')
_SETTLEMENT_POSTFIX_BEFORE_RE = re.compile(
    rf'\b(?:{STREET_TYPES}|р-н|р-он|район|района|обл|область|области|край|края|респ|республика|республики|округ|округа)\.?\s*$'
)
_SETTLEMENT_BEFORE_RE = re.compile(rf'(?:\b(?:{STREET_TYPES}|им|имени)\.?\s*|\b[а-яa-z]\.\s*)$')
_SETTLEMENT_AFTER_RE = re.compile(
    rf'^\s+(?:[а-яa-z]\.\s*)*{STREET_TYPES}(?:\.?\s*(?:,|$|\b(?:дом|д|зд|здание|стр|корп|к)\b)|\s+\d+[а-яa-z]?(?:[/\\]\d+)?(?:\s*(?:,|$|\b(?:к|корп|корпус|стр|строение|лит|литера|кв|пом|оф|маг|м-н|тц|трц|тк)\b)))'
)
_ADMIN_REGION_PATS = [
    re.compile(r'\b([а-яa-z0-9\-]+)\s+(?:обл|область|области|край|края|респ|республика|республики|р-н|район|района|округ|округа|ао|с/п|с/с|с/о|г/п)\b'),
    re.compile(r'\b(?:обл|область|области|край|края|респ|республика|республики|р-н|район|района|округ|округа|ао|с/п|с/с|с/о|г/п)\.?\s*([а-яa-z0-9\-]+)'),
]
_PART_SKIP_RE = re.compile(rf'\b(?:{STREET_TYPES}|дом|д|зд|здание|стр|корп|кв|рынок)\b')
_PART_STREET_TYPE_RE = re.compile(rf'\b(?:{STREET_TYPES})\b')
_PART_HOUSE_ONLY_RE = re.compile(r'\b(?:дом|д|зд|здание|стр|корп|кв)\b')
_PART_ADMIN_RE = re.compile(
    r'\b(?:обл|област[ьи]|кра[йя]|респ|республик[аи]|р-н|р-он|район\w*|округ\w*|ао|россия|рф|м\.?\s*о\.?)\b'
    r'|(?<![а-яa-z])пл?[/\\]р\.?(?![а-яa-z])'
)
_PART_DISTRICT_ADJ_RE = re.compile(r'(?:ский|цкий|ской|цкой)$')

_STREET_PATTERNS_RE = [re.compile(p) for p in STREET_PATTERNS]
_STREET_CAND_SPLIT_RE = re.compile(
    r'(?<=[а-яa-z])\s+\d+(?!-[а-яa-z])\b|\s+\b(?:дом|д|зд|стр|корп|к|пом|оф|кв|ртт|маг|магазин|гастроном|универсам|супермаркет|гипермаркет|аптека|рынок|кафе|павильон|место|бутик|контейнер|тц|трц|тк)\b'
)
_STREET_CAND_TRIM_RE = re.compile(r'^\d+(?![\d_])\s*|(?:\s+|^)\d+$')
_FB_TAIL_RE = re.compile(
    r'\b(?:дом|здание|ртт|магазин|гастроном|универсам|супермаркет|гипермаркет|аптека|павильон|контейнер|бутик|тц|трц|тк)\b'
    r'|\bс/м\b'
    r'|\b(?:д|зд)\.?\s*(?:№\s*)?\d+[а-яa-z]?\b'
    r'|\bмаг(?:\.|(?=\s|$|["«„,]))'
    r'|\b\d+[а-яa-z]?(?:[/\\]\d+)?\s+(?:ртт|маг|магазин|гастроном|универсам|супермаркет|аптека|тц|трц|тк|павильон)\b'
)

# Numbered / lettered street helper regexes
_NUM_ST_RE1 = re.compile(
    r'(?:^|[^а-яa-z0-9])(\d+)(?:-?(?:й|я|ый|ая|ой|ий|е|ое))?\s*'
    r'(?:в\.?\s*о\.?\s*)?(линия|квартал|кв-л|квл|мкр-н|мкр|микрорайон)\b'
)
_NUM_ST_RE2 = re.compile(
    r'\b(линия|квартал|кв-л|квл|мкр-н|мкр|микрорайон)\.?\s*(?:№\s*)?(\d+)(?:-?(?:й|я|ый|ая|ой|ий|е|ое))?(?=$|[^а-яa-z0-9])'
)
_NUM_ST_RE3 = re.compile(
    r'(?:^|[^а-яa-z0-9])(\d+)(?:-?(?:й|я|ый|ая|ой|ий)\s*(переулок|пер|проезд|пр-д|улица|ул)\b|\s+(переулок|пер|проезд|пр-д)\s+(?:ул|улица)\b)'
)
_NUM_ST_RE4 = re.compile(
    r'\b(переулок|пер|проезд|пр-д|улица|ул)\.?\s*(\d+)-?(?:й|я|ый|ая|ой|ий)\b'
)
_NUM_ST_RE5 = re.compile(
    r'(?:^|[,\s])([а-яa-z])\s+(квартал|кв-л|мкр-н|мкр|микрорайон)'
    r'(?:\.?\s*(?:,|$|\b(?:дом|д|зд|стр|корп|к|тер|территория)\b|\d))'
)
_NUM_ST_RE6 = re.compile(
    r'\b(квартал|кв-л|мкр-н|мкр|микрорайон)\.?\s+([а-яa-z])(?=$|[\s,])(?!\s*\d)'
)

_DM_MINI_RE = re.compile(r'^ДМ\s+МИНИ\b')
_DM_RE = re.compile(r'^ДМ\b')
_DM_ZOO_RE = re.compile(r'^ЗОО\b')
_DM_RC_RE = re.compile(r'^РЦ\b')

_DROGERI_CODE_RE = re.compile(
    r'(?:улыбка\s+радуги|эра\s+take\s+off)[^a-zа-я0-9]*0*([1-9]\d*|0)\b',
    re.IGNORECASE,
)
_STREET_TYPE_RE = re.compile(
    r'\b(ул|улица|пр-кт|пр-т|пр|проспект|пл|площадь|б-р|бульвар|пер|переулок|ш|шоссе|наб|набережная|аллея|ал|проезд|пр-д|линия|тракт|дорога)\.?(?=\s|,|$|\d)',
    re.IGNORECASE,
)
_STREET_TYPE_MAP = {
    'ул': 'ул', 'улица': 'ул',
    'пр-кт': 'пр', 'пр-т': 'пр', 'пр': 'пр', 'проспект': 'пр',
    'пл': 'пл', 'площадь': 'пл',
    'б-р': 'бр', 'бульвар': 'бр',
    'пер': 'пер', 'переулок': 'пер',
    'ш': 'ш', 'шоссе': 'ш',
    'наб': 'наб', 'набережная': 'наб',
    'аллея': 'ал', 'ал': 'ал',
    'проезд': 'прд', 'пр-д': 'прд',
    'линия': 'лин',
    'тракт': 'тр',
    'дорога': 'дор',
}


def extract_drogeri_code(name: str) -> str:
    """
    Extracts canonical integer store code (without leading zeros) for ДРОГЕРИ РИТЕЙЛ ООО
    ('Улыбка Радуги' / 'ЭРА take off'), explicitly excluding legacy 'Альпари' store codes.
    """
    if not name:
        return ""
    s = str(name).strip().replace("ё", "е").replace("Ё", "Е")
    if "альпари" in s.lower():
        return ""
    m = _DROGERI_CODE_RE.search(s)
    return m.group(1) if m else ""


def extract_street_type(addr: str) -> str:
    """Extracts normalized Russian street type ('ул', 'пр', 'пл', 'бр', 'пер', 'ш', 'наб', etc.)."""
    if not addr:
        return ""
    s = str(addr).lower().replace("ё", "е")
    m = _STREET_TYPE_RE.search(s)
    return _STREET_TYPE_MAP.get(m.group(1), "") if m else ""

# Federal subject / region extraction for cross-region code-collision guards (never matches street names!)
_REGION_OBL_RE = re.compile(
    r'\b(московск\w*|ленинградск\w*|краснодарск\w*|ставропольск\w*|ростовск\w*|нижегородск\w*|самарск\w*|'
    r'свердловск\w*|новосибирск\w*|челябинск\w*|воронежск\w*|волгоградск\w*|пермск\w*|красноярск\w*|приморск\w*|'
    r'хабаровск\w*|сахалинск\w*|амурск\w*|иркутск\w*|омск\w*|тюменск\w*|кемеровск\w*|томск\w*|алтайск\w*|'
    r'архангельск\w*|вологодск\w*|кировск\w*|курск\w*|белгородск\w*|брянск\w*|тульск\w*|калужск\w*|рязанск\w*|'
    r'ярославск\w*|костромск\w*|ивановск\w*|владимирск\w*|тверск\w*|смоленск\w*|псковск\w*|новгородск\w*|'
    r'мурманск\w*|калининградск\w*|саратовск\w*|пензенск\w*|ульяновск\w*|оренбургск\w*|астраханск\w*|'
    r'тамбовск\w*|липецк\w*|орловск\w*|курганск\w*|забайкальск\w*|камчатск\w*|магаданск\w*|еврейск\w*)'
    r'\s+(?:обл|област[ьи]|кра[йя]|автономн\w*)\b'
)
_REGION_RESP_RE = re.compile(
    r'(?<!ул\. )(?<!улица )(?<!пр\. )(?<!проспект )(?<!пер\. )(?<!переулок )(?<!ш\. )(?<!шоссе )'
    r'(?:\b(татарстан|башкортостан|башкири[яиею]|дагестан|чеченск\w*\s+респ\w*|чечн[яиею]|ингушети[яиею]|'
    r'осети[яиею]|алани[яиею]|рсо|'
    r'(?<!красный\s)(?<!старый\s)крым|севастопол[ьяюе]|'
    r'днр|донецк\w*\s+(?:народн\w*|обл\w*|респ\w*)|лнр|луганск\w*\s+(?:народн\w*|обл\w*|респ\w*)|'
    r'марий|чуваш(?:и[яиею]|ск\w*\s+респ\w*)|удмурт(?:и[яиею]|ск\w*\s+респ\w*)|мордови[яиею]|калмыки[яиею]|'
    r'адыге[яиею](?!-)|якути[яиею]|саха|буряти[яиею]|коми|карели[яиею]|хакаси[яиею]|тыв[аыеу]|тув[аыеу]|'
    r'хмао|ханты-?мансийск\w*|югр[аеы]\s+ао|янао|ямало-?ненецк\w*|'
    r'кабардино|кбр|карачаево|кчр|'
    r'респ(?:ублика)?\.?\s+алта[йя]|алта[йя]\s+респ\w*|^\s*алтай(?=\s*,))\b'
    r'|(?:р[еу]спублик[аи])\s*(башкортостан)\b)'
    r'(?!\s*(?:ул|улица|пер|переулок|пр-кт|пр-т|прт|пр|проспект|ш|шоссе|б-р|бульвар|пл|площадь|наб|набережная|проезд|пр-д)\b)'
)
_REGION_MSK_RE = re.compile(
    r'(?:^|[,;\s])(?:г\.?\s*москва|москва\s+г\b|мо\s*,)'
    r'|^\s*(?:\d{6}\s*,\s*)?(?:россия\s*,\s*)?москва\s*,'
)
_REGION_SPB_RE = re.compile(
    r'(?:^|[,;\s])(?:г\.?\s*санкт-петербург|санкт-петербург\s+г\b|спб\b)'
    r'|^\s*(?:\d{6}\s*,\s*)?(?:россия\s*,\s*)?санкт-петербург\s*,'
)


def extract_region_key(addr: str, street_col: str = "") -> str:
    """
    Extracts canonical Russian federal subject key from explicit regional markers in address.
    Merges Moscow+MO ('мск_мо'), SPb+LO ('спб_ло'), Crimea+Sevastopol ('крым'), DNR/LNR variants.
    Never matches street names like 'Московское ш.', 'Севастопольский прт', or 'ул. Осетинская'.
    """
    for src in (addr, street_col):
        t = normalize_text(src)
        if not t:
            continue
        m = _REGION_OBL_RE.search(t)
        if m:
            r = m.group(1)[:6]
            if r == 'москов':
                return 'мск_мо'
            if r == 'ленинг':
                return 'спб_ло'
            return r
        m2 = _REGION_RESP_RE.search(t)
        if m2:
            raw_m = (m2.group(1) or m2.group(2) or '').strip()
            r = raw_m[:6]
            if r in ('днр', 'донецк'):
                return 'днр'
            if r in ('лнр', 'луганс'):
                return 'лнр'
            if r in ('крым', 'севаст'):
                return 'крым'
            if r.startswith('осети') or r.startswith('алани') or r == 'рсо':
                return 'осетия'
            if r.startswith('башкор') or r.startswith('башкир'):
                return 'башкир'
            if r.startswith('якути') or r == 'саха':
                return 'саха'
            if r in ('хмао', 'ханты', 'ханты-') or r.startswith('югр'):
                return 'хмао'
            if r in ('янао', 'ямало', 'ямало-'):
                return 'янао'
            if r.startswith('чуваш'):
                return 'чуваш'
            if r.startswith('чечен') or r.startswith('чечн'):
                return 'чечня'
            if r.startswith('адыге'):
                return 'адыгея'
            if r.startswith('кабард') or r == 'кбр':
                return 'кбр'
            if r.startswith('карача') or r == 'кчр':
                return 'кчр'
            if r.startswith('тыв') or r.startswith('тув'):
                return 'тыва'
            if 'алта' in raw_m:
                return 'респ_алтай'
            return r
        if _REGION_MSK_RE.search(t):
            return 'мск_мо'
        if _REGION_SPB_RE.search(t):
            return 'спб_ло'
    return ""


def normalize_text(text: str) -> str:
    """Basic text normalization: lowercase, 'ё'->'е', uniform whitespace."""
    if not text:
        return ""
    t = str(text).lower().replace("ё", "е")
    t = _WS_RE.sub(' ', t)
    return t.strip()


def extract_km(text: str) -> str:
    """
    Extracts kilometer marker from an address or store name string.
    e.g. '7-й км, 2' -> '7'
         '7-й (автодорога Пятницкое шоссе тер.) км, 2' -> '7'
         '7 км Пятницкого ш.' -> '7'
         '24й км. МКАД' -> '24'
         'Московское ш., 18 км' -> '18'
         'км 12' -> '12'
    """
    if not text:
        return ""
    t = normalize_text(text)
    m1 = _KM_RE1.search(t)
    if m1:
        return m1.group(1)
    m2 = _KM_RE2.search(t)
    if m2:
        return m2.group(1)
    return ""


def stem_street_token(token: str) -> str:
    """
    Stems Russian street/highway adjective endings to a canonical root.
    e.g. 'пятницкое' / 'пятницкого' -> 'пятницк'
         'таллинское' / 'таллинского' -> 'таллин'
         'московское' / 'московского' -> 'москов'
    """
    if not token:
        return ""
    t = token.lower()
    for suffix in (
        'ского', 'ской', 'ском', 'ское', 'ская', 'ский', 'скому', 'скую', 'ские', 'ских',
        'ного', 'ной', 'ном', 'ное', 'ная', 'ный', 'ному', 'ную', 'ные', 'ных',
        'ового', 'овой', 'овом', 'овое', 'овая', 'овый', 'овому', 'овую', 'овые', 'овых',
        'ого', 'ому', 'ым', 'им', 'ом', 'ем', 'ой', 'ей', 'ая', 'яя', 'ое', 'ее', 'ый', 'ий', 'ые', 'ие', 'ую', 'юю',
    ):
        if t.endswith(suffix) and len(t) - len(suffix) >= 3:
            return t[:-len(suffix)]
    return t


def _preclean_raw_address(addr: str) -> str:
    """Splits CamelCase glued street prefixes ('улМира', 'улС оветская') before lowercasing."""
    if not addr:
        return ""
    s = str(addr)
    s = _GLUED_UL_SPLIT_RE.sub(r'ул \1\2', s)
    s = _GLUED_ST_PREFIX_RE.sub(r'\1 \2', s)
    return s


def extract_house_components(addr: str) -> Tuple[str, str]:
    """
    Extracts house number components from an address string.
    Returns: (base_house, full_house)
    e.g. 'дом № 5а' -> ('5', '5а')
         'зд.7 к.4' -> ('7', '7к4')
         '15 стр 3' -> ('15', '15к3')
         '15, к 3' -> ('15', '15к3')
         '33\\19' -> ('33', '33/19')
         'б\\н' or no house -> ('б/н', 'б/н')
    """
    t = normalize_text(_preclean_raw_address(addr))
    if not t:
        return "б/н", "б/н"

    # Explicit marker: б/н, б\н, б.н., без номера, n/a, n\a
    if _HOUSE_BN_RE.search(t):
        return "б/н", "б/н"

    # Strip phone numbers before house extraction so phone digits are never parsed as house numbers
    t = _PHONE_RE.sub(' ', t)

    # Strip glued trailing accounting IDs (e.g. 'д. 15_41931' -> 'д. 15', 'д. 92/9_31827' -> 'д. 92/9')
    t = _GLUED_ID_RE.sub(' ', t)

    # Normalize repeated slashes ('д.7//6' -> 'д.7/6')
    t = _DOUBLE_SLASH_RE.sub('/', t)

    # Remove 6-digit postal code
    t = _POSTAL_RE.sub('', t)

    # Separate house numbers glued directly to Cyrillic street names ('ул Макаренко18/1' -> 'ул Макаренко 18/1')
    t = _GLUED_WORD_HOUSE_RE.sub(r'\1 \2', t)

    # Strip trailing 5+ digit internal accounting/GLN codes after slash (e.g. 'д. 18 / 390645030')
    t = _TRAILING_GLN_RE.sub('', t).strip()

    # Unwrap single-letter house literas enclosed in quotes (e.g. '2"А"' -> '2а', '93 «А» база' -> '93а база')
    t = _QUOTED_LIT_RE.sub(r'\1\2', t)
    t = _QUOTED_KORP_LIT_RE.sub(r'\1 \2', t)

    # Strip trailing annotations in parentheses like "(А)", "(К)", "(пом. 3)"
    t = _TRAILING_PAREN_RE.sub('', t).strip()

    # Unwrap comma-separated single-letter house literas ('ул. Чапаева, 74, а,' -> 'ул. Чапаева, 74а,', 'Пугачева ул, 1, б,' -> '1б,')
    t = _COMMA_LIT_RE.sub(r'\1\2', t)

    # Strip trailing apartment column in 1C/KLADR CSV exports ('Лесная ул,4,,52' -> 'Лесная ул,4')
    t = _CSV_APT_TAIL_RE.sub(r'\1', t)
    t = _CSV_LEAD_APT_TAIL_RE.sub(r'\1', t)
    # Convert 1C/KLADR CSV korpus column ('Горького ул, 97, 1,' -> 'Горького ул, 97 корп 1'; ',,,,Якутск,,Курашова,29,2,' -> '29 корп 2')
    t = _CSV_KORP_TAIL_RE.sub(r'\1 корп \2', t)
    t = _CSV_LEAD_KORP_TAIL_RE.sub(r'\1 корп \2', t)

    # Mask km phrases (e.g. "7-й км", "24 км", "км 18") so kilometer numbers are not mistaken for house numbers
    t = _KM_MASK_RE.sub(' ', t)

    # Cut off interior unit info (apartment, office, room, market stall/booth/pavilion)
    # Skip 'кв-л' and 'кв. <quarter>, д. <num>' so quarter prefixes before a house number are not cut off
    t = _UNIT_SPLIT_RE.split(t)[0].strip()

    # Strip trailing office/apartment dash suffix after slash fraction ('23/1-2' -> '23/1', '8/2-3' -> '8/2')
    t = _SLASH_UNIT_TAIL_RE.sub(r'\1', t)

    # 1. House with korpus/building/stroenie: e.g. "15, к 3", "д.15,к.3", "15 стр 3", "дом 2 стр Б"
    m1 = _HOUSE_M1_RE.search(t)
    if m1:
        base_num = m1.group(1)
        lit = m1.group(2) or ''
        slash = m1.group(3) or ''
        korp = m1.group(4) or m1.group(5) or ''
        full = base_num + lit
        if slash:
            full += '/' + slash
        if korp:
            full += 'к' + korp
        return base_num, full

    # 2. Explicit marker: дом, д., зд., здание, вл, влд, владение, уч, участок, з/у
    m2 = _HOUSE_M2_RE.search(t)
    if m2:
        base_num = m2.group(1)
        lit = m2.group(2) or ''
        slash = m2.group(3) or ''
        full = base_num + lit
        if slash:
            full += '/' + slash
        return base_num, full

    # 3. корпус / строение directly followed by number (standalone, e.g. "стр 15", "к514")
    m3 = _HOUSE_M3_RE.search(t)
    if m3:
        base_num = m3.group(1)
        lit = m3.group(2) or ''
        return base_num, base_num + lit

    # Strip date/anniversary numbers (e.g. "8 марта", "9 мая", "1905 года", "30-летия Победы")
    t_no_date = _DATE_STRIP_RE.sub('', t)

    # Cut off trailing shop/RTT descriptions when a house digit already precedes them
    # (e.g. 'ул. Украинская 36 РТТ маг. "10"' -> 'ул. Украинская 36', 'ул. Мира, 25, 1, м-н "Кураж"' -> '... 25, 1')
    shop_parts = _SHOP_TAIL_SPLIT_RE.split(t_no_date, maxsplit=1)
    if len(shop_parts) > 1 and _LEAD_DIGITS_RE.search(shop_parts[0]):
        t_no_date = shop_parts[0]

    # 4. Number at end of address string or after comma: e.g. "Татищева бульвар, 6а" or "ул 21"
    t_no_date = t_no_date.rstrip(' ,.;')
    # 4a. Non-CSV trailing '<house>, <1-2 digit korpus/unit>' after a street (e.g. 'пер. Школьный 3, 1', 'ул. Мира, 25, 1', 'Профсоюзная ул 7,1')
    if _PART_STREET_TYPE_RE.search(t_no_date):
        m_ck = _COMMA_KORP_END_RE.search(t_no_date)
        if m_ck:
            base_num = m_ck.group(1)
            lit = m_ck.group(2) or ''
            korp = m_ck.group(3)
            return base_num, f"{base_num}{lit}к{korp}"

    m4 = _HOUSE_M4_RE.search(t_no_date)
    if m4:
        base_num = m4.group(1)
        lit = m4.group(2) or ''
        slash = m4.group(3) or ''
        full = base_num + lit
        if slash:
            full += '/' + slash
        return base_num, full

    # 5. Standalone number (with optional slash fraction like 399/1) that is not postal code
    nums = _HOUSE_M5_RE.findall(t_no_date)
    if nums:
        val = _SLASH_SPACE_RE.sub('/', nums[-1])
        base = _LEAD_DIGITS_RE.match(val).group(0)
        return base, val

    # If no number at all is specified in address: "б/н"
    return "б/н", "б/н"


NON_ALPHA_CODE_NOISE = {
    'ооо', 'рц', 'ао', 'зао', 'ип', 'фл', 'флп', 'спд', 'общий', 'бонус',
    'опт', 'розница', 'склад', 'рынок', 'долг', 'нал', 'упд', 'ртт',
    'магазин', 'сельмаг', 'колосок', 'продукты', 'аптека', 'весна',
    'универсам', 'гастроном', 'палатка', 'киоск', 'ларек',
    'закрыт', 'закрыта', 'закрыто', 'закр', 'реконструкция',
}
GENERIC_STORE_PREFIXES = {
    'дискаунтер', 'гипермаркет', 'супермаркет', 'магазин', 'маг', 'тт',
}


def _format_store_code(raw_code: str, distributor: str = "") -> str:
    """Normalizes extracted store code and applies 3-digit zero-padding where configured."""
    code = raw_code.upper().translate(CYR_TO_LAT)
    if distributor in PAD_3DIGIT_CODE_NETWORKS and code.isdigit() and len(code) in (1, 2):
        code = code.zfill(3)
    return code


def extract_leading_accounting_id(name: str) -> str:
    """Extracts a leading 4-7 digit distributor accounting ID (e.g. '31305.маг. Домик' -> '31305')."""
    if not name:
        return ""
    m = _SC_LEADING_ID_EXTRACT_RE.match(str(name))
    return m.group(1) if m else ""


def extract_store_code(
    name: str,
    distributor: str = "",
    allow_alpha_code: Optional[bool] = None,
    strict_regular: bool = False,
) -> str:
    """
    Extracts store code / number from a store name.
    Purely alphabetical codes (without digits) are restricted to ALPHA_CODE_NETWORKS.
    When strict_regular=True (non-national distributors), skips leading accounting IDs,
    generic 'Гастроном №1'/'Оптовик №1', and bare house numbers in text.
    """
    if not name:
        return ""
    t = str(name).strip().replace("ё", "е").replace("Ё", "Е")
    allow_alpha = (distributor in ALPHA_CODE_NETWORKS) if allow_alpha_code is None else allow_alpha_code

    # Always strip non-code numeric patterns: '100% п/о', 'дог№7', 'дом № 52', 'рынок №2', phones, INN/OGRN
    t_clean = _SC_STRIP_NOISE_RE.sub(' ', t).strip()
    if strict_regular:
        t_clean = _SC_GENERIC_NO_RE.sub(' ', t_clean)
        t_clean = _SC_LEADING_ID_EXTRACT_RE.sub(' ', t_clean).strip()

    # 1. Number marker: № 604, №604, N 604, #604
    m_no = _SC_NO_RE.search(t_clean)
    if m_no:
        return _format_store_code(m_no.group(1), distributor)

    # 1b. Regular distributor slash store codes: e.g. 'ИП Губанов Р.Ю./128 Новокуйбышевск 3' -> '128'
    if strict_regular:
        m_sl = _SC_SLASH_CODE_RE.search(t_clean)
        if m_sl:
            return _format_store_code(m_sl.group(1), distributor)

    # 2. Parentheses code: e.g. '(001) MYTISHI', 'Ашан (036) KUNCEVO', '(023) ADYGEYA', '(719) REUTOV'
    m_paren = _SC_PAREN_RE.search(t_clean)
    if m_paren:
        raw_code = m_paren.group(1)
        if any(c.isdigit() for c in raw_code) or (
            allow_alpha
            and len(raw_code) >= 2
            and raw_code.isupper()
            and raw_code.lower() not in NON_ALPHA_CODE_NOISE
        ):
            return _format_store_code(raw_code, distributor)

    # 3. Known chain prefixes followed by explicit separator or digits:
    # e.g. 'Дикси ДИКСИ-78510', 'ДИКСИ-47122', 'МЕТРО 52', 'Ашан 25', 'Лента 8', 'Лента611', 'Дискаунтер_HAOK'
    m_pref = _SC_PREF_RE.search(t_clean)
    if m_pref:
        prefix, raw_code = m_pref.group(1).lower(), m_pref.group(2)
        if raw_code.lower() not in {'ооо', 'рц', 'ао', 'зао'}:
            has_digit = any(c.isdigit() for c in raw_code)
            is_upper_latin_code = len(raw_code) == 4 and raw_code.isascii() and raw_code.isupper()
            if has_digit or (
                allow_alpha
                and len(raw_code) >= 2
                and raw_code.isupper()
                and raw_code.lower() not in NON_ALPHA_CODE_NOISE
                and (prefix not in GENERIC_STORE_PREFIXES or is_upper_latin_code)
            ):
                return _format_store_code(raw_code, distributor)

    # 3b. Metro Cash & Carry masters with city between prefix and 1-3 digit code (e.g. 'МЕТРО Уфа 27', 'МЕТРО Москва 18')
    if not strict_regular:
        m_metro = _SC_METRO_CITY_RE.search(t_clean)
        if m_metro:
            return _format_store_code(m_metro.group(1), distributor)

    # 4. Pure code: 1 to 7 alphanumeric characters (e.g. '1', '36', '5268', '548', '363H', 'HA3A', '204', 'ЯРС')
    if _SC_PURE_RE.match(t_clean):
        if any(c.isdigit() for c in t_clean) or (allow_alpha and t_clean.lower() not in NON_ALPHA_CODE_NOISE):
            return _format_store_code(t_clean, distributor)

    # 5. Digits/code followed by chain name: e.g. '77531 Дикси', '5024-Пятерочка г. Москва'
    m_trail = _SC_TRAIL_RE.search(t_clean)
    if m_trail:
        raw_code = m_trail.group(1)
        if any(c.isdigit() for c in raw_code) or (
            allow_alpha
            and len(raw_code) >= 2
            and raw_code.isupper()
            and raw_code.lower() not in NON_ALPHA_CODE_NOISE
        ):
            return _format_store_code(raw_code, distributor)

    # 6. Alphanumeric store codes in mixed text (e.g. H085, 304S, 31Y6, E231)
    # Disabled for regular distributors so house numbers ('д. 116', 'Гагарина 114', 'Винника 35Д') are never mistaken for codes;
    # for regular distributors, still capture explicit uppercase brand/dock codes like 'ГИП50' / 'ГИП60'.
    if not strict_regular:
        is_auchan = ('ашан' in t_clean.lower()) or ('ашан' in str(distributor).lower())
        for m_code in _SC_MIXED_RE.finditer(t_clean):
            raw_code = m_code.group(1)
            if any(c.isdigit() for c in raw_code):
                if is_auchan and raw_code.isdigit() and len(raw_code) == 4 and 1990 <= int(raw_code) <= 2039:
                    continue
                return _format_store_code(raw_code, distributor)
    else:
        for m_bn in _SC_BRAND_NUM_RE.finditer(t_clean):
            if m_bn.group(1).lower() not in _SC_BRAND_NUM_STOP:
                return _format_store_code(m_bn.group(0), distributor)

    return ""


def _strip_leading_accounting_id(text: str) -> str:
    """Removes leading distributor numeric accounting IDs (e.g. '3907.', '124395 '), keeping '1000 Мелочей'."""
    stripped = _STRIP_LEAD_ACC_ID_RE.sub(' ', text)
    return stripped if _HAS_LETTER_RE.search(stripped) else text


def clean_store_name(name: str, strip_leading_id: bool = False) -> str:
    """
    Cleans a store name by removing legal forms (ООО, ИП, ФЛП, Индивидуальный предприниматель, Торговый дом),
    payment/accounting noise tails, INN/OGRN, punctuation, initials, and km markers.
    """
    if not name:
        return ""
    t = str(name).lower().replace("ё", "е")
    if strip_leading_id:
        t = _strip_leading_accounting_id(t)
    # Separate 6-digit postal codes glued directly to preceding letters (e.g. 'ИП628606', 'физ.лицо454139', 'ПО623842')
    t = _GLUED_POSTAL_SPLIT_RE.sub(' ', t)
    # Remove leading country prefix 'РФ ...'
    t = _CLEAN_RF_RE.sub(' ', t)
    # Remove delivery/status annotations
    t = _CLEAN_DELIV_RE.sub(' ', t)
    t = _CLEAN_PAREN_NOISE_RE.sub(' ', t)
    t = _CLEAN_IP_FULL_RE.sub(' ', t)
    t = _CLEAN_OOO_FULL_RE.sub(' ', t)
    t = _CLEAN_TD_FULL_RE.sub(' ', t)
    t = _CLEAN_FIZ_LITSO_RE.sub(' ', t)
    t = _CLEAN_PCT_PO_RE.sub(' ', t)
    t = _CLEAN_PO_RE.sub(' ', t)
    t = _CLEAN_UPD_RASX_RE.sub(' ', t)
    t = _CLEAN_DAYS_RE.sub(' ', t)
    t = _CLEAN_PAY_NOISE_RE.sub(' ', t)
    t = _CLEAN_DOC_NOISE_RE.sub(' ', t)
    t = _CLEAN_INN_RE.sub(' ', t)
    t = _CLEAN_TEL_RE.sub(' ', t)
    # Remove quotes, brackets, store symbols
    t = _CLEAN_QUOTES_RE.sub(' ', t)
    # Remove person initials like "в.в.", "е.а.", "а.в" without chopping the first letter of following words
    t = _CLEAN_INITIALS_RE.sub(' ', t)
    # Remove km phrases (e.g. "7 км", "7-й км")
    t = _CLEAN_KM_RE.sub(' ', t)
    words = _ALNUM_WORD_RE.findall(t)
    cleaned = [w for w in words if w not in LEGAL_FORMS]
    # Remove format word 'розница' only if other meaningful tokens remain
    if any(w != 'розница' for w in cleaned):
        cleaned = [w for w in cleaned if w != 'розница']
    return ' '.join(cleaned)


PATRONYMIC_ENDINGS = ('ович', 'евич', 'ич', 'овна', 'евна', 'ична', 'инична', 'оглы', 'кызы')
NON_SURNAME_WORDS = LEGAL_FORMS | ADDRESS_STOP_WORDS | {
    'индивидуальный', 'предприниматель', 'продукты', 'аптека', 'торг', 'рынок',
    'павильон', 'место', 'контейнер', 'бутик', 'отдел', 'секция', 'ларек',
    'киоск', 'хозяин', 'хозяюшка', 'галамарт', 'краснодар', 'москва', 'россия',
    'украина', 'розница', 'опт', 'общий', 'бонус', 'договора', 'нет', 'бывш',
}


def normalize_surname(surname: str) -> str:
    """Normalizes Russian feminine surname endings to masculine base for family matching."""
    s = surname.lower().replace('ё', 'е')
    for f_end, m_end in (
        ('ова', 'ов'), ('ева', 'ев'), ('ина', 'ин'), ('ына', 'ын'),
        ('ская', 'ский'), ('цкая', 'цкий'),
    ):
        if s.endswith(f_end) and len(s) > len(f_end) + 2:
            return s[:-len(f_end)] + m_end
    return s


def normalize_patronymic(patronymic: str) -> str:
    """Normalizes patronymic gender endings (e.g. 'арменовна' -> 'арменович', 'кызы' -> 'оглы')."""
    p = patronymic.lower().replace('ё', 'е').strip()
    for f_end, m_end in (
        ('овна', 'ович'), ('евна', 'евич'), ('ична', 'ич'), ('инична', 'ич'),
    ):
        if p.endswith(f_end) and len(p) > len(f_end) + 2:
            return p[:-len(f_end)] + m_end
    if p.endswith(' кызы'):
        return p[:-5] + ' оглы'
    return p


def _extract_fio_components(name: str) -> Optional[Tuple[str, str, str, Set[str]]]:
    """
    Internal helper returning (norm_surname, norm_patronymic, raw_first_name, raw_fio_tokens)
    for a full Cyrillic FIO in a store/legal name.
    """
    if not name:
        return None
    t = str(name).lower().replace('ё', 'е')
    if _FIO_CORP_RE.search(t) and not _FIO_INDIV_RE.search(t):
        return None
    t = _strip_leading_accounting_id(t)
    t = _CLEAN_IP_FULL_RE.sub(' ', t)
    t = _FIO_DAYS_RE.sub(' ', t)
    words = [w for w in _CYR_WORD_RE.findall(t) if len(w) >= 2 and w not in NON_SURNAME_WORDS]
    if len(words) < 3:
        return None
    for idx in range(2, min(len(words), 6)):
        w = words[idx]
        if w in ('оглы', 'кызы') and idx >= 3:
            surname, first_name, raw_pat = words[idx - 3], words[idx - 2], f"{words[idx - 1]} {w}"
            raw_tokens = {surname, first_name, words[idx - 1], w}
        elif w.endswith(PATRONYMIC_ENDINGS) and w not in ('оглы', 'кызы'):
            surname, first_name, raw_pat = words[idx - 2], words[idx - 1], w
            raw_tokens = {surname, first_name, w}
        else:
            continue
        if len(surname) >= 3 and len(first_name) >= 2:
            return normalize_surname(surname), normalize_patronymic(raw_pat), first_name, raw_tokens
    return None


def extract_fio_surname_patronymic(name: str) -> Optional[Tuple[str, str]]:
    """
    Extracts normalized (surname, patronymic) from a full Cyrillic FIO in store name.
    Returns None if the record does not contain a recognizable Surname + Name + Patronymic
    or appears to be an LLC/corporate entity (ООО/ЗАО/ОАО/ПАО without ИП/ФЛП/СПД).
    """
    comp = _extract_fio_components(name)
    return (comp[0], comp[1]) if comp else None


def extract_fio_tokens(name: str) -> Set[str]:
    """Returns the set of raw FIO words (surname, first name, patronymic) if a full FIO is present."""
    comp = _extract_fio_components(name)
    return comp[3] if comp else set()


def extract_market_units(text: str) -> Dict[str, Set[str]]:
    """
    Extracts explicit numbered market/warehouse unit identifiers from a name/address string.
    e.g. 'Вл Викалина 3 ряд 38 склад (Азиева)' -> {'ряд': {'3'}, 'склад': {'38'}}
         'Место № 13,14,15' -> {'место': {'13', '14', '15'}}
         'конт 13-16' -> {'контейнер': {'13', '14', '15', '16'}}
    """
    if not text:
        return {}
    t = normalize_text(text)
    units: Dict[str, Set[str]] = {}

    def _add_nums(unit_type: str, num_blob: str) -> None:
        canon = _MARKET_UNIT_GROUPS[unit_type]
        bucket = units.setdefault(canon, set())
        # Expand small ranges like 13-16
        for rm in _NUM_RANGE_RE.finditer(num_blob):
            a, b = int(rm.group(1)), int(rm.group(2))
            if 0 < a <= b and (b - a) <= 10:
                for x in range(a, b + 1):
                    bucket.add(str(x))
            else:
                bucket.add(rm.group(1))
                bucket.add(rm.group(2))
        for n in _LEAD_DIGITS_RE.findall(num_blob):
            bucket.add(str(int(n)))

    for m in _MARKET_UNIT_RE.finditer(t):
        if m.group(1):
            _add_nums(m.group(1), m.group(2))
        else:
            _add_nums(m.group(4), m.group(3))
    return units


def extract_detskiy_mir_format(name: str) -> str:
    """
    Extracts store format prefix for 'ДЕТСКИЙ МИР ПАО'.
    Returns one of: 'ДМ МИНИ', 'ДМ', 'ЗОО', 'РЦ', or ''.
    """
    if not name:
        return ""
    n = str(name).strip().upper().replace("Ё", "Е")
    if _DM_MINI_RE.match(n):
        return "ДМ МИНИ"
    if _DM_RE.match(n):
        return "ДМ"
    if _DM_ZOO_RE.match(n):
        return "ЗОО"
    if _DM_RC_RE.match(n):
        return "РЦ"
    return ""


def _extract_numbered_or_lettered_street(text: str) -> List[str]:
    """
    Extracts canonical numbered/lettered street or microdistrict tokens when no word-named street exists.
    e.g. '1 Линия ул' / '1-я Линия ул' -> ['1_линия']
         '4 Квартал ул' / '4-й кв-л' / 'кв-л 4' -> ['4_квартал']
         '35-й мкр' / '24 мкр' / 'микрорайон 5' -> ['35_мкр'], ['24_мкр'], ['5_мкр']
         'пер 5-й' / 'ул. 5-ый переулок' -> ['5_пер']
         'Квартал А' / 'В мкр' -> ['а_квартал'], ['в_мкр']
    """
    m = _NUM_ST_RE1.search(text)
    if m:
        return [f"{m.group(1)}_{_NUM_UNIT_CANON[m.group(2)]}"]

    m = _NUM_ST_RE2.search(text)
    if m:
        return [f"{m.group(2)}_{_NUM_UNIT_CANON[m.group(1)]}"]

    m = _NUM_ST_RE3.search(text)
    if m:
        unit = m.group(2) or m.group(3)
        return [f"{m.group(1)}_{_NUM_UNIT_CANON[unit]}"]

    m = _NUM_ST_RE4.search(text)
    if m:
        return [f"{m.group(2)}_{_NUM_UNIT_CANON[m.group(1)]}"]

    m = _NUM_ST_RE5.search(text)
    if m:
        return [f"{m.group(1)}_{_NUM_UNIT_CANON[m.group(2)]}"]

    m = _NUM_ST_RE6.search(text)
    if m:
        return [f"{m.group(2)}_{_NUM_UNIT_CANON[m.group(1)]}"]

    return []


def extract_alt_street_tokens(raw_addr: str) -> List[str]:
    """
    Extracts former/alternative street name tokens from parenthetical '(бывш. ...)' annotations
    (e.g. 'ул. Центральная (бывш. Ленина), д. 94' -> ['ленина']).
    """
    if not raw_addr or 'бывш' not in str(raw_addr).lower():
        return []
    t = normalize_text(_preclean_raw_address(raw_addr))
    t = _ANNIV_RE.sub(r'\1_лет', t)
    m = _BYVSH_STREET_RE.search(t)
    if not m:
        return []
    cand = _STREET_CAND_SPLIT_RE.split(m.group(1).strip())[0]
    cand = _STREET_CAND_TRIM_RE.sub('', cand).strip()
    return [
        w for w in _WORD_RE.findall(cand)
        if len(w) >= 3 and w not in EXPLICIT_STREET_STOP_WORDS and ('_' in w or not any(c.isdigit() for c in w))
    ]


def _clean_corner_street_tokens(raw_street: str) -> List[str]:
    """Cleans street name fragment inside a corner address match."""
    cand = _ANNIV_RE.sub(r'\1_лет', raw_street.strip())
    cand = _STREET_CAND_TRIM_RE.sub('', cand).strip()
    return [
        w for w in _WORD_RE.findall(cand)
        if len(w) >= 3 and w not in _CORNER_STREET_REJECT_WORDS and ('_' in w or not any(c.isdigit() for c in w))
    ]


def extract_corner_addresses(raw_addr: str) -> List[Tuple[List[str], str, str]]:
    """
    Detects corner/intersection addresses with two distinct streets and two houses:
      - Type A: 'ул. Свободы, 226/Строителей, 12', 'ул. Октябрьская, д. 21/ул. Рожкова, д. 25'
      - Type B: 'ул. Комсомольская/ул. Пушкина 106 Б/1 А', 'ул. Епифанская/ул. Кирова, д. 128/8'
    Returns list of 2 valid (street_tokens, base_house, full_house) sides, or [] for non-corner addresses.
    """
    if not raw_addr or '/' not in str(raw_addr):
        return []
    t = normalize_text(_preclean_raw_address(raw_addr))
    t = _PHONE_RE.sub(' ', t)
    t = _GLUED_ID_RE.sub(' ', t)
    t = _DOUBLE_SLASH_RE.sub('/', t)
    t = _POSTAL_RE.sub('', t)
    t = _GLUED_WORD_HOUSE_RE.sub(r'\1 \2', t)
    t = _TRAILING_GLN_RE.sub('', t)
    t = _UNIT_SPLIT_RE.split(t)[0].strip()

    m_a = _CORNER_TYPE_A_RE.search(t)
    if m_a:
        st1 = _clean_corner_street_tokens(m_a.group(1))
        st2 = _clean_corner_street_tokens(m_a.group(4))
        b1, l1 = m_a.group(2), m_a.group(3) or ''
        b2, l2 = m_a.group(5), m_a.group(6) or ''
        if st1 and st2 and st1 != st2:
            return [(st1, b1, b1 + l1), (st2, b2, b2 + l2)]

    m_b = _CORNER_TYPE_B_RE.search(t)
    if m_b:
        st1 = _clean_corner_street_tokens(m_b.group(1))
        st2 = _clean_corner_street_tokens(m_b.group(2))
        b1, l1 = m_b.group(3), m_b.group(4) or ''
        b2, l2 = m_b.group(5), m_b.group(6) or ''
        if st1 and st2 and st1 != st2:
            return [(st1, b1, b1 + l1), (st2, b2, b2 + l2)]

    return []


def extract_address_details_full(raw_addr: str) -> Tuple[str, str, str, List[str], Set[str]]:
    """
    Extracts normalized address details including all detected settlement tokens:
    Returns: (base_house, full_house, city, street_tokens, all_settlements)
    """
    t = normalize_text(_preclean_raw_address(raw_addr))
    # Strip trailing annotations in parentheses
    t = _TRAILING_PAREN_RE.sub('', t).strip()
    base_house, full_house = extract_house_components(raw_addr)

    # Clean address from postal code, municipal 'г.о.' prefix, parenthetical rural-settlement/district annotations
    addr_clean = _POSTAL_RE.sub('', t)
    addr_clean = _GLUED_WORD_HOUSE_RE.sub(r'\1 \2', addr_clean)
    addr_clean = _GO_PREFIX_RE.sub(' ', addr_clean)
    addr_clean = _PAREN_ADMIN_RE.sub(' ', addr_clean)
    addr_clean_raw_parens = addr_clean
    addr_clean = addr_clean.replace('(', ' , ').replace(')', ' , ').replace('_', ' ')
    # Mask km phrases before street extraction so km digits/units don't pollute street tokens
    addr_clean_no_km = _KM_MASK_RE.sub(' ', addr_clean)
    # Canonicalize anniversary street numbers ('30 лет Победы' / '30-летия Победы' -> '30_лет победы')
    addr_clean_no_km = _ANNIV_RE.sub(r'\1_лет', addr_clean_no_km)

    parts = [p.strip() for p in addr_clean.split(',') if p.strip()]

    city = ""
    settlement_words: Set[str] = set()
    detected_settlements: Set[str] = set()

    # Check major cities deterministically in ONE combined pre-compiled scan (supports glued 'гМосква')
    # Skip matches used as street names or districts/regions (e.g. 'р-н Волжский', 'Волжский р-н')
    city_matches = []
    for m_city in _MAJOR_CITIES_RE.finditer(t):
        mc = m_city.group(1)
        prefix_ctx = t[max(0, m_city.start(1) - 16):m_city.start(1)]
        suffix_ctx = t[m_city.end(1):min(len(t), m_city.end(1) + 16)]
        if _MAJOR_CITY_PRE_RE.search(prefix_ctx):
            continue
        if not _MAJOR_CITY_G_RE.search(prefix_ctx) and _MAJOR_CITY_SUF_RE.search(suffix_ctx):
            continue
        city_matches.append((m_city.start(1), -len(mc), mc))
    if city_matches:
        city_matches.sort()
        best_city = city_matches[0][2]
        settlement_words.update(best_city.split())
        detected_settlements.update(best_city.split())
        city = best_city

    # Check settlement indicators (ignore slash admin abbreviations like 'с/п', 'с/с', 'с/о', 'г/п',
    # person initials inside street names, and digit-starting house tokens like 'д. 2А' / 'д. 6А').
    # Prefer prefix settlement patterns (pat_idx 0..2) over postfix KLADR format (pat_idx 3) so
    # comma-less 'р-н Шенкурский с Ровдино' or 'ул. Коммунаров д. 30, г. Донецк' never capture districts/streets.
    prefix_candidates: List[Tuple[int, int, str]] = []
    postfix_candidates: List[Tuple[int, int, str]] = []
    for pat_idx, pat in enumerate(_SETTLEMENT_PATS):
        for m in pat.finditer(addr_clean):
            w = m.group(1).strip()
            if len(w) < 2 or w[0].isdigit():
                continue
            if pat_idx in (1, 2):
                before_ctx = addr_clean[max(0, m.start() - 20):m.start()]
                after_ctx = addr_clean[m.end():min(len(addr_clean), m.end() + 30)]
                if _SETTLEMENT_BEFORE_RE.search(before_ctx):
                    continue
                if _SETTLEMENT_AFTER_RE.search(after_ctx):
                    continue
            elif pat_idx == 3:
                before_ctx = addr_clean[max(0, m.start() - 20):m.start()]
                if _SETTLEMENT_POSTFIX_BEFORE_RE.search(before_ctx):
                    continue
            if w not in {'ул', 'улица', 'дом', 'стр', 'корп', 'кв', 'пом', 'обл', 'область', 'край', 'район', 'рн', 'р-н'}:
                settlement_words.add(w)
                if '-' in w:
                    settlement_words.update(w.split('-'))
                if w not in ADDRESS_STOP_WORDS:
                    detected_settlements.add(w)
                    if pat_idx < 3:
                        prefix_candidates.append((m.start(), pat_idx, w))
                    else:
                        postfix_candidates.append((m.start(), pat_idx, w))

    # Case-sensitive lowercase 'а.' (аул) check on raw address so 'А.Невского ул' / 'А.Миттова б-р' never trigger
    raw_addr_str = str(raw_addr or "")
    for m_aul in _AUL_SHORT_ORIG_RE.finditer(raw_addr_str):
        w = m_aul.group(1).strip().lower().replace('ё', 'е')
        if len(w) < 2 or w[0].isdigit():
            continue
        after_raw = raw_addr_str[m_aul.end():min(len(raw_addr_str), m_aul.end() + 30)].lower().replace('ё', 'е')
        if _SETTLEMENT_AFTER_RE.search(after_raw):
            continue
        if w not in {'ул', 'улица', 'дом', 'стр', 'корп', 'кв', 'пом', 'обл', 'область', 'край', 'район', 'рн', 'р-н'}:
            settlement_words.add(w)
            if '-' in w:
                settlement_words.update(w.split('-'))
            if w not in ADDRESS_STOP_WORDS:
                detected_settlements.add(w)
                prefix_candidates.append((m_aul.start(), 1, w))
    if not city:
        if prefix_candidates:
            prefix_candidates.sort()
            city = prefix_candidates[0][2]
        elif postfix_candidates:
            postfix_candidates.sort()
            city = postfix_candidates[0][2]

    # Detect administrative regions and districts to prevent them from leaking into street tokens
    for pat in _ADMIN_REGION_PATS:
        for m in pat.finditer(addr_clean):
            w = m.group(1).strip()
            if len(w) >= 2 and not w[0].isdigit() and w not in {'ул', 'улица', 'дом', 'стр', 'корп', 'кв', 'пом'}:
                settlement_words.add(w)

    # Detect city from comma-separated parts if not found (skip street/house-bearing or comma-less whole strings)
    for part in parts:
        if _PART_SKIP_RE.search(part):
            continue
        words = _ALNUM_WORD_RE.findall(part)
        if len(parts) == 1 and len(words) > 4:
            continue
        if any(w in {'г', 'город', 'пгт', 'рп', 'гп', 'сп', 'п', 'поселок'} for w in words):
            c_words = [w for w in words if len(w) >= 2 and w not in ADDRESS_STOP_WORDS and not w[0].isdigit()]
            if c_words:
                settlement_words.update(c_words)
                detected_settlements.update(c_words)
                if not city:
                    city = ' '.join(c_words)

    # Fallback for '<Region>, <City>, <Street>, <House>' without explicit 'г.' marker:
    # Case A: explicit street type follows (e.g. 'Московская обл., Климовск, Симферопольская улица, 11',
    #         'Сахалинская область, Южно-Сахалинск, Ново-Александровск, ул. Советская 137',
    #         'Алтай Респ, Усть-Канский, Усть-Кан, ул. Октябрьская') -> walk forward after last admin part,
    #         skipping leading district adjectives ('Усть-Канский', 'Томский') ONLY when another settlement follows.
    # Case B: no explicit street type, but <Region>, [<District>,] <City>, <Street>, <д./дом> has >= 2 parts between
    #         region and house (e.g. 'Московская обл., Жуковский, Баженова, д.2 а'); the last part before <д.> is
    #         always the street and is excluded from city candidates.
    if not city and len(parts) >= 3:
        admin_idxs = [i for i, p in enumerate(parts) if _PART_ADMIN_RE.search(p)]
        if admin_idxs:
            street_idxs = [i for i, p in enumerate(parts) if _PART_STREET_TYPE_RE.search(p)]
            cand_list: List[List[str]] = []
            if street_idxs and street_idxs[0] > admin_idxs[0]:
                st_i = street_idxs[0]
                start_i = max(i for i in admin_idxs if i < st_i) + 1
                for j in range(start_i, st_i):
                    pj = parts[j]
                    if _PART_SKIP_RE.search(pj) or _PART_ADMIN_RE.search(pj) or any(ch.isdigit() for ch in pj):
                        continue
                    w_j = [w for w in _CITY_HYPHEN_WORD_RE.findall(pj) if len(w) >= 3 and w not in ADDRESS_STOP_WORDS and not w[0].isdigit()]
                    if 1 <= len(w_j) <= 2:
                        cand_list.append(w_j)
            elif not street_idxs:
                last_reg = admin_idxs[-1]
                house_idxs = [i for i, p in enumerate(parts) if i > last_reg and _PART_HOUSE_ONLY_RE.search(p)]
                if house_idxs and house_idxs[0] - last_reg >= 3:
                    for j in range(last_reg + 1, house_idxs[0] - 1):
                        pj = parts[j]
                        if _PART_SKIP_RE.search(pj) or _PART_ADMIN_RE.search(pj) or any(ch.isdigit() for ch in pj):
                            continue
                        w_j = [w for w in _CITY_HYPHEN_WORD_RE.findall(pj) if len(w) >= 3 and w not in ADDRESS_STOP_WORDS and not w[0].isdigit()]
                        if 1 <= len(w_j) <= 2:
                            cand_list.append(w_j)
            if cand_list:
                chosen_words = cand_list[-1]
                for idx_pos, w_j in enumerate(cand_list):
                    if idx_pos < len(cand_list) - 1 and len(w_j) == 1 and _PART_DISTRICT_ADJ_RE.search(w_j[0]):
                        continue
                    chosen_words = w_j
                    break
                city = ' '.join(chosen_words)
                settlement_words.update(chosen_words)
                for w in chosen_words:
                    if '-' in w:
                        settlement_words.update(w.split('-'))
                detected_settlements.update(chosen_words)

    # Extract clean street tokens using explicit street patterns on text without km
    # Inside explicit street patterns (e.g. 'ул. Московская'), region adjectives are valid street names
    city_tokens = set(city.split()) if city else set()
    street_words: List[str] = []
    explicit_fallback_words: List[str] = []
    for pat in _STREET_PATTERNS_RE:
        for m in pat.finditer(addr_clean_no_km):
            cand = _STREET_CAND_SPLIT_RE.split(m.group(1).strip())[0]
            cand = _STREET_CAND_TRIM_RE.sub('', cand).strip()
            cand_tokens = _WORD_RE.findall(cand)
            words = [
                w for w in cand_tokens
                if len(w) >= 3 and w not in EXPLICIT_STREET_STOP_WORDS and w not in settlement_words and ('_' in w or not any(c.isdigit() for c in w))
            ]
            if not words:
                # Preserve street names matching an oblast adjective (e.g. 'Московская обл, Подольск, ул. Московская')
                words = [
                    w for w in cand_tokens
                    if len(w) >= 3 and w not in EXPLICIT_STREET_STOP_WORDS and w not in city_tokens and ('_' in w or not any(c.isdigit() for c in w))
                ]
            if words:
                street_words = words
                break
            if not explicit_fallback_words and ',' not in m.group(0):
                cand_fb = [
                    w for w in cand_tokens
                    if len(w) >= 3 and not any(c.isdigit() for c in w) and (
                        w in NAMED_STOPWORD_STREETS or (w in city_tokens and w not in ADDRESS_STOP_WORDS)
                    )
                ]
                if cand_fb:
                    explicit_fallback_words = cand_fb
        if street_words:
            break

    # Numbered/lettered lines, quarters, microdistricts, lanes (e.g. '1 Линия ул', '4 Квартал ул', '35-й мкр')
    if not street_words:
        street_words = _extract_numbered_or_lettered_street(addr_clean_no_km)

    # Restore explicit stopword or village-named street (e.g. 'Набережная ул', 'Российская ул', 'Ананур ул')
    if not street_words and explicit_fallback_words:
        street_words = explicit_fallback_words

    # Fallback if street pattern didn't match: exclude all region/city/settlement/stop words
    if not street_words:
        addr_no_parens = _PARENS_ANY_RE.sub(' ', addr_clean_raw_parens).replace('_', ' ')
        addr_no_parens_no_km = _KM_MASK_RE.sub(' ', addr_no_parens)
        addr_no_parens_no_km = _ANNIV_RE.sub(r'\1_лет', addr_no_parens_no_km)
        fb_no_parens = _FB_TAIL_RE.split(addr_no_parens_no_km)[0]
        fb_text = _FB_TAIL_RE.split(addr_clean_no_km)[0]
        for candidate_src in (fb_no_parens, fb_text, addr_clean_no_km):
            all_words = _WORD_RE.findall(candidate_src)
            for w in all_words:
                if len(w) >= 3 and w not in ADDRESS_STOP_WORDS and w not in settlement_words and ('_' in w or not any(c.isdigit() for c in w)):
                    if not city or w not in city_tokens:
                        street_words.append(w)
            if street_words:
                break

    # For corner addresses ('ул. Свободы, 226/Строителей, 12' or 'ул. Комсомольская/ул. Пушкина 106 Б/1 А'),
    # keep side 1's street and house paired consistently (preventing cross-pairing street 1 with house 2).
    if '/' in t:
        corners = extract_corner_addresses(raw_addr)
        if corners:
            c1_st, c1_base, c1_full = corners[0]
            if not street_words or set(c1_st) & set(street_words):
                street_words = c1_st
            if base_house != c1_base:
                base_house = c1_base
                full_house = c1_full

    return base_house, full_house, city, street_words, detected_settlements


def extract_address_details(raw_addr: str) -> Tuple[str, str, str, List[str]]:
    """
    Extracts normalized address details:
    Returns: (base_house, full_house, city, street_tokens)
    """
    base_house, full_house, city, street_words, _ = extract_address_details_full(raw_addr)
    return base_house, full_house, city, street_words


def get_address_blocking_keys(
    raw_addr: str = "",
    store_name: str = "",
    base_house: Optional[str] = None,
    city: Optional[str] = None,
    street_tokens: Optional[List[str]] = None,
    store_code: Optional[str] = None,
    km: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """
    Generates multi-pass blocking keys for candidate retrieval.
    All keys are geographically anchored to prevent cross-region false matches.
    Can use pre-extracted features or extract them on the fly from raw_addr.
    """
    if base_house is None or city is None or street_tokens is None:
        b_h, _, c, s_tokens = extract_address_details(raw_addr)
        base_house = base_house if base_house is not None else b_h
        city = city if city is not None else c
        street_tokens = street_tokens if street_tokens is not None else s_tokens

    if km is None and raw_addr:
        km = extract_km(raw_addr) or extract_km(store_name)

    if not base_house:
        base_house = "б/н"

    keys = []
    city_token = city.split()[0] if city else ""

    if store_code is None and store_name:
        store_code = extract_store_code(store_name)

    # Geographically anchored code keys (city + code or street + code)
    if store_code:
        if city_token:
            keys.append((f"{city_token}_code_{store_code}", "code"))
        for st in street_tokens[:2]:
            keys.append((f"{st}_code_{store_code}", "code"))

    # Street and city keys with house number
    stemmed_tokens = [stem_street_token(st) for st in street_tokens]

    if not street_tokens and city_token and base_house != "б/н":
        keys.append((f"city_{city_token}", base_house))

    if city_token:
        for st in street_tokens[:3]:
            keys.append((f"{city_token}_{st}", base_house))
        for stem in stemmed_tokens[:3]:
            if stem:
                keys.append((f"{city_token}_{stem}", base_house))

    for st in street_tokens[:3]:
        keys.append((st, base_house))

    for stem in stemmed_tokens[:3]:
        if stem and stem not in street_tokens:
            keys.append((stem, base_house))

    # KM-based blocking keys
    if km:
        keys.append((f"km_{km}", base_house))
        for stem in stemmed_tokens[:2]:
            if stem:
                keys.append((f"{stem}_km{km}", "km"))

    return keys
