"""Outlets Deduplication Engine."""

from collections import defaultdict
import re
from typing import List, Dict, Any, Tuple, Optional
from rapidfuzz import fuzz

from config import (
    NATIONAL_NETWORKS,
    TANDER_DISTRIBUTOR,
    OKEY_DISTRIBUTOR,
    AUCHAN_DISTRIBUTOR,
    DROGERI_DISTRIBUTOR,
    PYATEROCHKA_DISTRIBUTOR,
    STRICT_SUBNETWORK_DISTRIBUTORS,
    CODE_AND_SUBNETWORK_DISTRIBUTORS,
    CODE_BASED_NETWORKS,
    PAD_3DIGIT_CODE_NETWORKS,
    ALPHA_CODE_NETWORKS,
    GLOBUS_DISTRIBUTOR,
    GLOBUS_CITY_ABBREVIATIONS,
    DETSKIY_MIR_DISTRIBUTOR,
    STATUS_IDENTICAL,
    STATUS_SIMILAR,
    STATUS_UNIQUE,
    NAME_EXACT_THRESHOLD,
    NAME_SIMILAR_THRESHOLD,
    BORDER_AGGLOMERATIONS,
)
from normalizer import (
    extract_address_details,
    extract_address_details_full,
    extract_alt_street_tokens,
    extract_corner_addresses,
    extract_house_components,
    extract_region_key,
    get_address_blocking_keys,
    extract_store_code,
    extract_leading_accounting_id,
    clean_store_name,
    normalize_text,
    extract_detskiy_mir_format,
    extract_drogeri_code,
    extract_street_type,
    extract_km,
    stem_street_token,
    extract_fio_surname_patronymic,
    extract_fio_tokens,
    extract_market_units,
    normalize_surname,
    LEGAL_FORMS,
    NON_SURNAME_WORDS,
    ADDRESS_STOP_WORDS,
)

# Optional descriptor/prefix stems allowed as one-sided extra tokens in street comparisons
STREET_OPTIONAL_TOKENS = {
    'бывш', 'им', 'имени', 'маршала', 'генерала', 'академика', 'адмирала',
    'проф', 'профессора', 'просп', 'ул', 'пр', 'пер', 'мик', 'мкр',
    'маг', 'ртт', 'помещ', 'донецк', 'донецкая', 'рынок', 'центральн',
}
# Generic honorific/title street tokens that alone must NOT override cross-region conflicts (e.g. 'Адмирала Макарова' vs 'Адмирала Старикова')
_STREET_TITLE_ONLY = {
    'адмирала', 'маршала', 'генерала', 'академика', 'проф', 'профессора',
    'им', 'имени', 'героя', 'летчика', 'космонавта', 'братьев', 'сестер',
}

# Address words/abbreviations ignored when verifying real entity-name similarity for address-in-name records
_ADDR_NAME_NOISE = ADDRESS_STOP_WORDS | {
    'пр', 'кт', 'д', 'к', 'с', 'п', 'г', 'р', 'н', 'л', 'ца', 'он',
    'помещ', 'корп', 'стр', 'лит', 'з', 'зд', 'влд', 'вл', 'уч',
    'обл', 'респ', 'рф', 'до', 'б', 'двлд',
}

# Generic non-brand words that alone do NOT prove two distinct FIOs or legal entities are the same shop
_GENERIC_ENTITY_WORDS = {
    'продукты', 'прод', 'хозтовары', 'бытовая', 'химия', 'хозмаг', 'офис',
    'договор', 'реализации', 'реализация', 'розница', 'опт', 'склад', 'база',
    'рынок', 'павильон', 'контейнер', 'бутик', 'место', 'отдел', 'секция',
    'этаж', 'фарм', 'аптека', 'товары', 'для', 'основной', 'резерв',
    'торговый', 'центр', 'комплекс', 'здание', 'помещение',
}

_GENERIC_LEGAL_PLACEHOLDERS = {
    'конечный потребитель', 'частное лицо', 'физ лицо', 'физическое лицо',
    'розничный покупатель', 'покупатель', 'население', 'сотрудники',
}

_CORP_BRIDGE = r'(?:(?:тд|тк|тпк|гк|рс)[\s"\'«»„“”]+)?'
_CORP_NAME_RE = re.compile(
    rf'\b(?:ооо|зао|оао|пао|ао)[\s"\'«»„“”]+{_CORP_BRIDGE}([а-яa-z0-9\-]{{2,}})\b'
    rf'|\b([а-яa-z0-9\-]{{2,}})[\s"\'«»„“”]+{_CORP_BRIDGE}(?:ооо|зао|оао|пао|ао)\b'
)
_EXPLICIT_ENTITY_MARKER_RE = re.compile(r'\b(?:ооо|зао|оао|пао|ао|ип|флп|фл|чп|спд)\b')
_LEGAL_MARKER_RE = re.compile(
    r'\b(?:ооо|зао|оао|пао|ао|ип|флп|фл|чп|спд|райпо|потребобществ[оа]|пк|кфх|гкфх|'
    r'индивидуальн(?:ый|ого)|обществ[оа]|физическ(?:ое|ого))\b'
)
_DIST_ADDR_REGION_RE = re.compile(
    r'\b([а-яa-z\-]{3,})\s+(?:р-н|р-он|район|района|обл|область|край|респ)\b|\b(?:р-н|р-он|район)\.?\s+([а-яa-z\-]{3,})'
)
_ALNUM_PART_RE = re.compile(r'[0-9а-яa-z]+')
_SHORT_CORP_RE = re.compile(r'\b(?:ооо|зао|оао|пао)\b')
_FIO_SPLIT_RE = re.compile(r'[\s\-]+')
_IP_INIT_SURNAME_RE = re.compile(
    r'(?:^|[\s,.;("«])(?:(?:ип|флп|спд|фл)\s+)?([а-яё]{3,})\s+[а-яё](?:\.\s*|\s+)[а-яё](?:\.|(?=$|[\s,;.)"»]))',
    re.IGNORECASE,
)


def filter_valid_rows(rows: List[tuple], col_indices: Dict[str, int]) -> Tuple[List[tuple], List[Tuple[str, str]]]:
    """
    Filters out malformed rows where IsVendor is neither '0' nor '1' (e.g. shifted CSV/Excel columns).
    Returns: (valid_rows, skipped_info) where skipped_info is [(id, raw_is_vendor), ...].
    """
    iv_idx = col_indices['IsVendor']
    id_idx = col_indices['id']
    valid_rows: List[tuple] = []
    skipped: List[Tuple[str, str]] = []
    for row in rows:
        raw_iv = str(row[iv_idx]).strip() if iv_idx < len(row) and row[iv_idx] is not None else ""
        if raw_iv in ('0', '1'):
            valid_rows.append(row)
        else:
            rid = str(row[id_idx]).strip() if id_idx < len(row) and row[id_idx] is not None else "?"
            skipped.append((rid, raw_iv))
    return valid_rows, skipped


def filter_tander_unset_subnetwork(rows: List[tuple], col_indices: Dict[str, int]) -> Tuple[List[tuple], int]:
    """
    Filters out distributor rows (IsVendor=0) of ТАНДЕР АО (take-off) с 01.04.2018
    whose Подсеть is '[not set]' or empty, removing them from deduplication altogether.
    Returns: (kept_rows, filtered_count).
    """
    iv_idx = col_indices['IsVendor']
    dist_idx = col_indices['Дистрибьютор']
    sub_idx = col_indices.get('Подсеть')
    if sub_idx is None:
        return rows, 0
    kept: List[tuple] = []
    filtered_cnt = 0
    for row in rows:
        if str(row[iv_idx]).strip() == '0':
            d = str(row[dist_idx]).strip() if row[dist_idx] is not None else ""
            if d == TANDER_DISTRIBUTOR:
                sub = str(row[sub_idx]).strip() if row[sub_idx] is not None else ""
                if not sub or sub.lower() in ('[not set]', 'none'):
                    filtered_cnt += 1
                    continue
        kept.append(row)
    return kept, filtered_cnt


def filter_inactive_national_masters(rows: List[tuple], col_indices: Dict[str, int]) -> Tuple[List[tuple], int]:
    """
    Pre-filters national-network coverage points (IsVendor=1) whose national networks have ZERO
    distributor rows (IsVendor=0) in the current input file.
    If the input file contains even ONE distributor row of a national network (including
    ОКЕЙ ООО (take off) rows routed to ГИПЕРГЛОБУС via Подсеть='Ru_Globus'), all coverage points
    of that network are automatically kept.
    """
    iv_idx = col_indices['IsVendor']
    dist_idx = col_indices['Дистрибьютор']
    sub_idx = col_indices.get('Подсеть')
    active_distributors = set()
    for row in rows:
        if str(row[iv_idx]).strip() == '0':
            d = str(row[dist_idx]).strip() if row[dist_idx] is not None else ""
            if d:
                if (
                    d == OKEY_DISTRIBUTOR
                    and sub_idx is not None
                    and sub_idx < len(row)
                    and normalize_text(str(row[sub_idx] or "")) == "ru_globus"
                ):
                    active_distributors.add(GLOBUS_DISTRIBUTOR)
                else:
                    active_distributors.add(d)

    kept: List[tuple] = []
    skipped_cnt = 0
    for row in rows:
        if str(row[iv_idx]).strip() == '1':
            d_raw = str(row[dist_idx]).strip() if row[dist_idx] is not None else ""
            allowed = {x.strip() for x in d_raw.split(';') if x.strip()}
            if (allowed & NATIONAL_NETWORKS) and not (allowed & active_distributors):
                skipped_cnt += 1
                continue
        kept.append(row)
    return kept, skipped_cnt


def is_subsequence_abbreviation(abbr: str, word: str) -> bool:
    """Checks if characters in abbr appear in sequence in word (case-insensitive)."""
    if not abbr or not word or len(abbr) > len(word):
        return False
    it = iter(word.lower())
    return all(c in it for c in abbr.lower())


def is_globus_short_record(name: str, addr: str, street: str, base_house: str = "б/н") -> bool:
    """Detects if a Globus record has only an abbreviation / short name and no full physical address."""
    addr_clean = addr.strip().upper()
    name_clean = name.strip().upper()
    has_no_real_address = (
        not street or not street.strip() or street.strip() == "None"
        or base_house == "б/н"
    )
    is_short_addr = len(addr_clean) <= 5 or addr_clean == name_clean or addr_clean in GLOBUS_CITY_ABBREVIATIONS
    is_short_name = len(name_clean) <= 4 or name_clean in GLOBUS_CITY_ABBREVIATIONS
    return is_short_addr and is_short_name and has_no_real_address


def get_globus_location_code(name: str, addr: str, street: str) -> Optional[str]:
    """
    Extracts hypermarket location code for Globus.
    Supports known dictionary abbreviations, city names, and dynamic acronym matching.
    """
    if "5025" in name:
        return "ТУЛ2"
    for abbr in sorted(GLOBUS_CITY_ABBREVIATIONS.keys(), key=len, reverse=True):
        if re.search(rf"\b{abbr}\b", name, re.IGNORECASE):
            return abbr
    for abbr, city in GLOBUS_CITY_ABBREVIATIONS.items():
        if city in name.lower() or city.replace("е", "ё") in name.lower():
            if abbr == "ТУЛ" and "215" in (addr + " " + street):
                return "ТУЛ2"
            return abbr
    for abbr, city in GLOBUS_CITY_ABBREVIATIONS.items():
        comb = (addr + " " + street).lower().replace("ё", "е")
        if city in comb:
            if abbr == "ТУЛ" and "215" in comb:
                return "ТУЛ2"
            return abbr
    # Dynamic acronym check for unknown city/location:
    for token in re.findall(r"\b[А-ЯA-Z]{3,4}\b", name):
        words = re.findall(r"[а-яa-z]{4,}", (addr + " " + street).lower())
        for w in words:
            if is_subsequence_abbreviation(token, w):
                return token
    return None


class OutletRecord:
    """Lightweight representation of an outlet record with pre-extracted features."""
    __slots__ = (
        'index',
        'raw_row',
        'id',
        'name',
        'legal_name',
        'clean_legal',
        'legal_fio_key',
        'address',
        'is_vendor',
        'distributor',
        'subnetwork',
        'base_house',
        'full_house',
        'city',
        'settlements',
        'region',
        'street_tokens',
        'alt_street_tokens',
        'alt_corners',
        'store_code',
        'leading_id',
        'clean_name',
        'blocking_keys',
        'is_national',
        'is_national_master',
        'globus_code',
        'is_globus_short',
        'dm_format',
        'drogeri_code',
        'street_type',
        'drogeri_stems',
        'drogeri_ambiguous_addr',
        'drogeri_has_coded_v1',
        'km',
        'allowed_distributors',
        'fio_key',
        'fio_tokens',
        'market_units',
    )

    def __init__(self, index: int, raw_row: tuple, col_indices: Dict[str, int]):
        self.index = index
        self.raw_row = raw_row

        self.id = str(raw_row[col_indices['id']]).strip()
        self.name = str(raw_row[col_indices['Name']]).strip()
        self.address = str(raw_row[col_indices['AccountingSystemAddress']]).strip()

        vendor_val = str(raw_row[col_indices['IsVendor']]).strip()
        self.is_vendor = 1 if vendor_val == '1' else 0

        if 'Подсеть' in col_indices:
            sub_val = raw_row[col_indices['Подсеть']]
            self.subnetwork = str(sub_val).strip() if (sub_val is not None and str(sub_val) != 'None') else ""
        else:
            self.subnetwork = ""

        self.distributor = str(raw_row[col_indices['Дистрибьютор']]).strip()
        # Route ОКЕЙ ООО (take off) distributor rows tagged Подсеть='Ru_Globus' into ГИПЕРГЛОБУС
        # (raw_row keeps the original distributor string untouched for output)
        if not self.is_vendor and self.distributor == OKEY_DISTRIBUTOR and normalize_text(self.subnetwork) == "ru_globus":
            self.distributor = GLOBUS_DISTRIBUTOR

        self.is_national = self.distributor in NATIONAL_NETWORKS
        self.allowed_distributors = {d.strip() for d in self.distributor.split(';') if d.strip()}
        self.is_national_master = bool(self.is_vendor and (self.allowed_distributors & NATIONAL_NETWORKS))

        legal_col_idx = col_indices.get('Юридическое название')
        if legal_col_idx is not None and legal_col_idx < len(raw_row):
            lv = raw_row[legal_col_idx]
            self.legal_name = str(lv).strip() if (lv is not None and str(lv).strip() != 'None') else ""
        else:
            self.legal_name = ""

        # Pre-extracted features from primary address
        base_h, full_h, city, street_tokens, settlements = extract_address_details_full(self.address)
        self.base_house = base_h
        self.full_house = full_h
        self.city = city
        self.settlements = settlements
        self.region = extract_region_key(self.address)
        self.street_tokens = street_tokens
        self.alt_street_tokens: List[str] = extract_alt_street_tokens(self.address) if 'бывш' in self.address.lower() else []
        self.alt_corners: List[Tuple[List[str], str, str]] = (
            extract_corner_addresses(self.address) if '/' in self.address else []
        )

        # Fallback to Street column if available and primary address was incomplete
        street_col_val = ""
        if 'Street' in col_indices:
            street_col = str(raw_row[col_indices['Street']]).strip()
            street_col_val = street_col
            if street_col and street_col != "None":
                if self.base_house == "б/н":
                    st_base, st_full = extract_house_components(street_col)
                    if st_base != "б/н":
                        self.base_house = st_base
                        self.full_house = st_full
                if not self.street_tokens or not self.city:
                    _, _, st_city, st_tokens, st_settlements = extract_address_details_full(street_col)
                    if not self.city and st_city:
                        self.city = st_city
                        self.settlements.update(st_settlements)
                    if not self.street_tokens and st_tokens:
                        self.street_tokens = st_tokens

        # Extract kilometer marker from address, Street column, or Name
        self.km = extract_km(self.address)
        if not self.km and street_col_val:
            self.km = extract_km(street_col_val)
        if not self.km and self.name:
            self.km = extract_km(self.name)

        allow_alpha = (
            bool(self.allowed_distributors & ALPHA_CODE_NETWORKS)
            if self.is_vendor
            else (self.distributor in ALPHA_CODE_NETWORKS)
        )
        has_national = self.is_national or self.is_national_master
        self.store_code = extract_store_code(
            self.name,
            self.distributor,
            allow_alpha_code=allow_alpha,
            strict_regular=not has_national,
        )
        self.leading_id = "" if has_national else extract_leading_accounting_id(self.name)

        # Strip embedded/glued address suffix from Name for regular distributors
        # (e.g. ОПТПРОМ 'Дачкин С.В. ИП624162, Свердловская обл...', 'Корюкова Н.В ИПСвердловская обл...',
        #  'Бурхонова Ш.М. ИП628606, ХМАО - Югра АО...') so glued address tails never break precision or recall.
        name_for_clean = self.name
        if not has_national and self.address and self.name:
            norm_n = normalize_text(self.name)
            norm_a = normalize_text(self.address)
            cut_pos = -1
            if len(norm_a) >= 12:
                idx = norm_n.find(norm_a[:12])
                if idx >= 3:
                    cut_pos = idx
            if cut_pos < 0 and len(norm_a) >= 6 and norm_a[:6].isdigit():
                postal6 = norm_a[:6]
                idx = norm_n.find(f"{postal6},")
                if idx < 0:
                    m_gl = re.search(rf'(?<=[а-яa-z]){postal6}\b', norm_n)
                    if m_gl:
                        idx = m_gl.start()
                if idx >= 3:
                    cut_pos = idx
            if cut_pos >= 3:
                prefix_part = norm_n[:cut_pos].strip(" ,;:-/")
                if sum(1 for ch in prefix_part if ch.isalpha()) >= 3:
                    name_for_clean = prefix_part

        self.clean_name = clean_store_name(name_for_clean, strip_leading_id=not has_national)
        self.fio_key: Optional[Tuple[str, str]] = (
            None if has_national else extract_fio_surname_patronymic(name_for_clean)
        )
        self.fio_tokens = set() if has_national else extract_fio_tokens(name_for_clean)
        self.market_units = {} if has_national else extract_market_units(f"{self.name} {self.address}")

        # Normalize Юридическое название and drop obvious self-distributor/generic/copied-signboard placeholders
        self.clean_legal = ""
        self.legal_fio_key: Optional[Tuple[str, str]] = None
        if not has_national and self.legal_name:
            leg_for_clean = self.legal_name
            if normalize_text(self.legal_name) == normalize_text(self.name) and name_for_clean != self.name:
                leg_for_clean = name_for_clean
            cl = clean_store_name(leg_for_clean, strip_leading_id=False)
            norm_addr = normalize_text(self.address)
            norm_leg = normalize_text(self.legal_name)
            norm_name = normalize_text(self.name)
            cand_fio = extract_fio_surname_patronymic(leg_for_clean)
            is_copied_signboard = (
                norm_leg == norm_name
                and cand_fio is None
                and not _LEGAL_MARKER_RE.search(norm_leg)
            )
            if cl and cl not in _GENERIC_LEGAL_PLACEHOLDERS and norm_leg != norm_addr and not is_copied_signboard:
                is_self_dist = False
                if not self.is_vendor and self.distributor:
                    cdist = clean_store_name(self.distributor, strip_leading_id=False)
                    if cdist:
                        dist_words = {w for w in cdist.split() if len(w) >= 3}
                        leg_words = {w for w in cl.split() if len(w) >= 3}
                        name_words = {w for w in self.clean_name.split() if len(w) >= 3}
                        if cl == cdist or (
                            dist_words and leg_words
                            and (dist_words <= leg_words or leg_words <= dist_words or (dist_words & leg_words))
                            and not (name_words & dist_words)
                            and fuzz.token_set_ratio(cl, cdist) >= 80
                        ):
                            is_self_dist = True
                if not is_self_dist:
                    self.clean_legal = cl
                    self.legal_fio_key = cand_fio
        self.dm_format: str = ""
        if self.distributor == DETSKIY_MIR_DISTRIBUTOR or (
            self.is_vendor
            and DETSKIY_MIR_DISTRIBUTOR in self.allowed_distributors
            and (self.subnetwork == "Ru_Детский мир" or "детский мир" in self.name.lower())
        ):
            self.dm_format = extract_detskiy_mir_format(self.name)

        self.globus_code: Optional[str] = None
        self.is_globus_short: bool = False
        if self.distributor == GLOBUS_DISTRIBUTOR or (
            self.is_vendor
            and GLOBUS_DISTRIBUTOR in self.allowed_distributors
            and (normalize_text(self.subnetwork) == "ru_globus" or "глобус" in self.name.lower())
        ):
            self.globus_code = get_globus_location_code(self.name, self.address, street_col_val)
            self.is_globus_short = is_globus_short_record(self.name, self.address, street_col_val, self.base_house)

        self.drogeri_code: str = ""
        self.street_type: str = ""
        self.drogeri_stems: frozenset = frozenset()
        self.drogeri_ambiguous_addr: bool = False
        self.drogeri_has_coded_v1: bool = False
        if self.distributor == DROGERI_DISTRIBUTOR or (
            self.is_vendor and DROGERI_DISTRIBUTOR in self.allowed_distributors
        ):
            self.drogeri_code = extract_drogeri_code(self.name)
            self.street_type = extract_street_type(self.address)
            if not self.street_type and street_col_val and street_col_val != "None":
                self.street_type = extract_street_type(street_col_val)
            self.drogeri_stems = frozenset(
                st_stem for st_stem in (stem_street_token(s) for s in self.street_tokens) if st_stem
            )

        if self.distributor == GLOBUS_DISTRIBUTOR:
            keys = []
            if self.globus_code:
                keys.append((f"globus_{self.globus_code}", "globus_code"))
            if not self.is_globus_short:
                keys.extend(get_address_blocking_keys(
                    raw_addr=self.address,
                    store_name=self.name,
                    base_house=self.base_house,
                    city=self.city,
                    street_tokens=self.street_tokens,
                    store_code=self.store_code,
                    km=self.km,
                ))
            self.blocking_keys = keys
        elif self.distributor == DETSKIY_MIR_DISTRIBUTOR:
            # Detskiy Mir outlets are strictly segmented by format ('ДМ', 'ДМ МИНИ', 'ЗОО', 'РЦ')
            fmt = self.dm_format or "ДМ"
            raw_keys = get_address_blocking_keys(
                raw_addr=self.address,
                store_name=self.name,
                base_house=self.base_house,
                city=self.city,
                street_tokens=self.street_tokens,
                store_code=self.store_code,
                km=self.km,
            )
            keys = [(f"dm_{fmt}_{k}", v) for k, v in raw_keys]
            if len(self.clean_name.split()) >= 2:
                keys.append((f"name_{self.distributor}_{self.clean_name}", "name"))
            self.blocking_keys = keys
        elif self.distributor == DROGERI_DISTRIBUTOR:
            # Hybrid blocking for ДРОГЕРИ РИТЕЙЛ ООО (Улыбка Радуги / Альпари):
            # Pass 1 by integer code without leading zeros; Pass 2 by full stemmed street + house
            keys = []
            if self.drogeri_code:
                keys.append((f"drog_code_{self.drogeri_code}", "drog_code"))
            if self.base_house and self.base_house != "б/н" and self.drogeri_stems:
                stems_key = "_".join(sorted(self.drogeri_stems))
                keys.append((f"drog_addr_{stems_key}_{self.base_house}", "drog_addr"))
            self.blocking_keys = keys
        elif self.distributor in CODE_BASED_NETWORKS:
            # Code-based networks match by store code (+ geo fallback keys for Auchan code-less coverage points)
            keys = []
            if self.store_code:
                keys.append((f"code_{self.distributor}_{self.store_code}", "code"))
            if self.distributor == AUCHAN_DISTRIBUTOR:
                for k, v in get_address_blocking_keys(
                    raw_addr=self.address,
                    store_name=self.name,
                    base_house=self.base_house,
                    city=self.city,
                    street_tokens=self.street_tokens,
                    store_code="",
                    km=self.km,
                ):
                    keys.append((f"auchan_geo_{k}_{v}", "auchan_geo"))
            self.blocking_keys = keys
        elif self.distributor in CODE_AND_SUBNETWORK_DISTRIBUTORS:
            # Matches strictly by Store Code + Subnetwork (e.g. Перекресток)
            clean_sub = normalize_text(self.subnetwork)
            if self.store_code and clean_sub:
                self.blocking_keys = [(f"code_sub_{self.distributor}_{self.store_code}_{clean_sub}", "code_sub")]
            else:
                self.blocking_keys = []
        elif self.distributor in STRICT_SUBNETWORK_DISTRIBUTORS:
            # Strict Name + Subnetwork distributors (Тандер)
            clean_n = normalize_text(self.name)
            clean_sub = normalize_text(self.subnetwork)
            if clean_n and clean_sub:
                self.blocking_keys = [(f"strict_sub_{self.distributor}_{clean_n}_{clean_sub}", "strict_sub")]
            else:
                self.blocking_keys = []
        elif self.is_vendor:
            # Master coverage points can match code-based networks, code+subnetwork networks, strict subnetwork networks, globus, or regular distributors
            keys = []
            if GLOBUS_DISTRIBUTOR in self.allowed_distributors:
                if self.subnetwork == "Ru_Globus" or "глобус" in self.name.lower():
                    code = get_globus_location_code(self.name, self.address, street_col_val)
                    if code:
                        keys.append((f"globus_{code}", "globus_code"))
            if DETSKIY_MIR_DISTRIBUTOR in self.allowed_distributors:
                if self.subnetwork == "Ru_Детский мир" or "детский мир" in self.name.lower():
                    fmt = extract_detskiy_mir_format(self.name) or "ДМ"
                    for k, v in get_address_blocking_keys(
                        raw_addr=self.address,
                        store_name=self.name,
                        base_house=self.base_house,
                        city=self.city,
                        street_tokens=self.street_tokens,
                        store_code=self.store_code,
                        km=self.km,
                    ):
                        keys.append((f"dm_{fmt}_{k}", v))
            if DROGERI_DISTRIBUTOR in self.allowed_distributors:
                if self.drogeri_code:
                    keys.append((f"drog_code_{self.drogeri_code}", "drog_code"))
                if self.base_house and self.base_house != "б/н" and self.drogeri_stems:
                    stems_key = "_".join(sorted(self.drogeri_stems))
                    keys.append((f"drog_addr_{stems_key}_{self.base_house}", "drog_addr"))
            if self.store_code:
                for net in CODE_BASED_NETWORKS:
                    if net in self.allowed_distributors:
                        c = self.store_code
                        if net in PAD_3DIGIT_CODE_NETWORKS and c.isdigit() and len(c) in (1, 2):
                            c = c.zfill(3)
                        keys.append((f"code_{net}_{c}", "code"))
            elif AUCHAN_DISTRIBUTOR in self.allowed_distributors:
                for k, v in get_address_blocking_keys(
                    raw_addr=self.address,
                    store_name=self.name,
                    base_house=self.base_house,
                    city=self.city,
                    street_tokens=self.street_tokens,
                    store_code="",
                    km=self.km,
                ):
                    keys.append((f"auchan_geo_{k}_{v}", "auchan_geo"))
            clean_sub = normalize_text(self.subnetwork)
            if self.store_code and clean_sub:
                for dist in CODE_AND_SUBNETWORK_DISTRIBUTORS:
                    if dist in self.allowed_distributors:
                        keys.append((f"code_sub_{dist}_{self.store_code}_{clean_sub}", "code_sub"))
            clean_n = normalize_text(self.name)
            if clean_n and clean_sub:
                for dist in STRICT_SUBNETWORK_DISTRIBUTORS:
                    if dist in self.allowed_distributors:
                        keys.append((f"strict_sub_{dist}_{clean_n}_{clean_sub}", "strict_sub"))
            keys.extend(get_address_blocking_keys(
                raw_addr=self.address,
                store_name=self.name,
                base_house=self.base_house,
                city=self.city,
                street_tokens=self.street_tokens,
                store_code=self.store_code,
                km=self.km,
            ))
            if self.alt_street_tokens:
                keys.extend(get_address_blocking_keys(
                    raw_addr="",
                    store_name="",
                    base_house=self.base_house,
                    city=self.city,
                    street_tokens=self.alt_street_tokens,
                    store_code="",
                    km="",
                ))
            for c_st, c_bh, _ in self.alt_corners:
                keys.extend(get_address_blocking_keys(
                    raw_addr="",
                    store_name="",
                    base_house=c_bh,
                    city=self.city,
                    street_tokens=c_st,
                    store_code="",
                    km="",
                ))
            if self.leading_id:
                for st in self.street_tokens[:2]:
                    keys.append((f"{st}_lid_{self.leading_id}", "lid"))
                if self.city:
                    keys.append((f"{self.city.split()[0]}_lid_{self.leading_id}", "lid"))
            if not self.is_national_master and self.city and self.base_house and self.base_house != "б/н":
                fio_sn = self.fio_key[0] if self.fio_key else (self.legal_fio_key[0] if self.legal_fio_key else "")
                if not fio_sn:
                    m_sn = _IP_INIT_SURNAME_RE.search(self.name)
                    if m_sn and m_sn.group(1).lower() not in NON_SURNAME_WORDS:
                        fio_sn = normalize_surname(m_sn.group(1))
                if fio_sn:
                    keys.append((f"city_{self.city.split()[0]}_fio_{fio_sn}", self.base_house))
            if len(self.clean_name.split()) >= 2:
                for dist in NATIONAL_NETWORKS:
                    if dist in self.allowed_distributors:
                        keys.append((f"name_{dist}_{self.clean_name}", "name"))
            self.blocking_keys = keys
        else:
            # Regular distributor outlets
            keys = get_address_blocking_keys(
                raw_addr=self.address,
                store_name=self.name,
                base_house=self.base_house,
                city=self.city,
                street_tokens=self.street_tokens,
                store_code=self.store_code,
                km=self.km,
            )
            if self.alt_street_tokens:
                keys.extend(get_address_blocking_keys(
                    raw_addr="",
                    store_name="",
                    base_house=self.base_house,
                    city=self.city,
                    street_tokens=self.alt_street_tokens,
                    store_code="",
                    km="",
                ))
            for c_st, c_bh, _ in self.alt_corners:
                keys.extend(get_address_blocking_keys(
                    raw_addr="",
                    store_name="",
                    base_house=c_bh,
                    city=self.city,
                    street_tokens=c_st,
                    store_code="",
                    km="",
                ))
            if self.leading_id:
                for st in self.street_tokens[:2]:
                    keys.append((f"{st}_lid_{self.leading_id}", "lid"))
                if self.city:
                    keys.append((f"{self.city.split()[0]}_lid_{self.leading_id}", "lid"))
            if self.city and self.base_house and self.base_house != "б/н":
                fio_sn = self.fio_key[0] if self.fio_key else (self.legal_fio_key[0] if self.legal_fio_key else "")
                if not fio_sn:
                    m_sn = _IP_INIT_SURNAME_RE.search(self.name)
                    if m_sn and m_sn.group(1).lower() not in NON_SURNAME_WORDS:
                        fio_sn = normalize_surname(m_sn.group(1))
                if fio_sn:
                    keys.append((f"city_{self.city.split()[0]}_fio_{fio_sn}", self.base_house))
            if len([w for w in self.clean_name.split() if len(w) >= 2]) >= 2:
                keys.append((f"name_{self.distributor}_{self.clean_name}", "name"))
            if _has_no_geography(self) and len(self.clean_name) >= 3:
                keys.append((f"empty_{self.distributor}_{self.clean_name}", "empty"))
            self.blocking_keys = keys


def _has_no_geography(rec: OutletRecord) -> bool:
    """Returns True when a record has no extracted city, street, house number, or highway km."""
    return (
        not rec.city
        and not rec.street_tokens
        and (not rec.base_house or rec.base_house == "б/н")
        and not rec.km
    )


def _address_completeness_rank(rec: OutletRecord) -> int:
    """
    Orders records from most complete physical address (0) to least complete (4)
    so real-addressed records become group leaders before partial, empty, or short records.
    """
    if getattr(rec, "is_globus_short", False):
        return 4
    has_house = bool(rec.base_house and rec.base_house != "б/н")
    has_street = bool(rec.street_tokens)
    has_city = bool(rec.city)
    has_km = bool(rec.km)
    if (has_city and has_street and has_house) or (has_km and has_street):
        return 0
    if has_house and (has_street or has_city):
        return 1
    if has_city or has_street or has_house or has_km:
        return 2
    return 3


def _has_conflicting_locations(locs: Dict[str, set]) -> bool:
    """
    Returns True when a (distributor, clean_name) pair spans 2+ conflicting real locations
    (different house numbers, non-overlapping street stems, or distinct cities).
    """
    if len(locs["houses"]) >= 2:
        return True
    cities = list(locs["cities"])
    for i in range(len(cities)):
        c1 = cities[i]
        c_set1 = set(c1.split())
        for j in range(i + 1, len(cities)):
            c2 = cities[j]
            if not (c_set1 & set(c2.split())) and fuzz.token_sort_ratio(c1, c2) < 65:
                return True
    streets = list(locs["streets"])
    for i in range(len(streets)):
        s1 = streets[i]
        s1_str = " ".join(sorted(s1))
        for j in range(i + 1, len(streets)):
            s2 = streets[j]
            if not (s1 & s2) and fuzz.token_sort_ratio(s1_str, " ".join(sorted(s2))) < 75:
                return True
    return False


def _parse_house_parts(full_house: str) -> Optional[Tuple[str, str, str, str]]:
    """Splits normalized full_house into (base_num, litera, slash_part, korpus_part)."""
    if not full_house or full_house == "б/н":
        return None
    m = re.match(r'^(\d+)([а-яa-z])?(?:/([0-9а-яa-z]+))?(?:к([0-9а-яa-z]+))?$', full_house)
    if not m:
        return None
    return m.group(1), m.group(2) or '', m.group(3) or '', m.group(4) or ''


def _analyze_house_match(full1: str, full2: str) -> Tuple[bool, bool]:
    """
    Compares two normalized full_house values.
    Returns (has_conflict, is_equivalent):
      - has_conflict is True when both specify different literas (40а vs 40б), different korpus/stroenie
        (2кб vs 2к16), or conflicting single-letter litera vs korpus (7а vs 7кб).
      - is_equivalent is True when exact, slash/korpus notation represents the same unit (35к12а vs 35/12а),
        or single-letter litera matches single-letter korpus/stroenie (7а vs 7ка).
    """
    if full1 == full2:
        return False, True
    p1 = _parse_house_parts(full1)
    p2 = _parse_house_parts(full2)
    if not p1 or not p2:
        return False, False
    _, lit1, slash1, korp1 = p1
    _, lit2, slash2, korp2 = p2
    if lit1 and lit2 and lit1 != lit2:
        return True, False
    if korp1 and korp2 and korp1 != korp2:
        return True, False
    if lit1 == lit2 and (
        (korp1 and slash2 and korp1 == slash2)
        or (korp2 and slash1 and korp2 == slash1)
    ):
        return False, True
    # Single-letter litera vs single-letter korpus/stroenie (e.g. '7а' vs '7ка' -> equivalent; '7а' vs '7кб' -> conflict)
    if (
        lit1 and not slash1 and not korp1
        and not lit2 and not slash2 and len(korp2) == 1 and korp2.isalpha()
    ):
        return (lit1 != korp2), (lit1 == korp2)
    if (
        lit2 and not slash2 and not korp2
        and not lit1 and not slash1 and len(korp1) == 1 and korp1.isalpha()
    ):
        return (lit2 != korp1), (lit2 == korp1)
    return False, False


def _is_fio_missing_patronymic_match(outlet1: OutletRecord, outlet2: OutletRecord) -> bool:
    """
    Matches 'Surname FirstName Patronymic' against 'Surname FirstName' when one record lacks patronymic
    and no conflicting corporate markers or extra words exist.
    """
    if (outlet1.fio_key is None) == (outlet2.fio_key is None):
        return False
    full_rec = outlet1 if outlet1.fio_key is not None else outlet2
    short_rec = outlet2 if outlet1.fio_key is not None else outlet1
    if re.search(r'\b(?:ооо|зао|оао|пао)\b', short_rec.name.lower()):
        return False
    short_words = short_rec.clean_name.split()
    full_words = full_rec.clean_name.split()
    if len(short_words) != 2 or len(full_words) < 3 or len(full_words) > 4:
        return False
    if any(not w.isalpha() or len(w) < 2 or w in NON_SURNAME_WORDS for w in short_words):
        return False
    return (
        normalize_surname(short_words[0]) == full_rec.fio_key[0]
        and short_words[1] in full_words
    )


def _has_code_network_region_conflict(
    outlet1: OutletRecord,
    outlet2: OutletRecord,
    code: str,
    allow_same_region_city_conflict: bool = False,
) -> bool:
    """
    Detects genuine reused-code / homonym collisions in CODE_BASED_NETWORKS and ТАНДЕР
    using AccountingSystemAddress ONLY (never the KLADR Street column).
    - Cross-region: conflicting explicit regions AND non-overlapping cities/settlements AND non-overlapping streets.
    - Same-region (enabled for ПЯТЁРОЧКА): distinct non-overlapping cities/settlements (not substrings in raw address
      and not in BORDER_AGGLOMERATIONS) AND strictly non-overlapping streets.
    """
    a1 = outlet1.address.lower().replace("ё", "е")
    a2 = outlet2.address.lower().replace("ё", "е")
    if len(a1) < 18 or len(a2) < 18:
        return False
    if code:
        code_re = rf'(?<![0-9a-zа-я]){re.escape(code.lower())}(?![0-9a-zа-я])'
        if re.search(code_re, a1) or re.search(code_re, a2):
            return False

    c1 = set(outlet1.city.split()) if outlet1.city else set()
    c2 = set(outlet2.city.split()) if outlet2.city else set()
    s1 = set(outlet1.street_tokens)
    s2 = set(outlet2.street_tokens)
    s1_core = (s1 - _STREET_TITLE_ONLY) or s1
    s2_core = (s2 - _STREET_TITLE_ONLY) or s2
    st1 = {stem_street_token(s) for s in s1_core if stem_street_token(s)}
    st2 = {stem_street_token(s) for s in s2_core if stem_street_token(s)}

    def _cities_compatible(fuzzy_thresh: int, allow_border_agg: bool = True, block_street_city_match: bool = False) -> bool:
        if not (outlet1.city and outlet2.city):
            return False
        if block_street_city_match:
            c1_in_a2 = (outlet1.city in a2) and (outlet1.city not in s2) and not (c1 & s2)
            c2_in_a1 = (outlet2.city in a1) and (outlet2.city not in s1) and not (c2 & s1)
        else:
            c1_in_a2 = outlet1.city in a2
            c2_in_a1 = outlet2.city in a1
        if (
            (c1 & c2)
            or (c1 & outlet2.settlements)
            or (c2 & outlet1.settlements)
            or (outlet1.settlements & outlet2.settlements)
            or c1_in_a2
            or c2_in_a1
            or fuzz.token_sort_ratio(outlet1.city, outlet2.city) >= fuzzy_thresh
        ):
            return True
        if allow_border_agg:
            for agg in BORDER_AGGLOMERATIONS:
                if any(c in agg for c in c1) and any(c in agg for c in c2):
                    return True
        return False

    def _streets_compatible(fuzzy_thresh: int) -> bool:
        if not (s1 and s2):
            return False
        if (
            (s1_core & s2_core)
            or (st1 & st2)
            or fuzz.token_sort_ratio(' '.join(s1_core), ' '.join(s2_core)) >= fuzzy_thresh
        ):
            return True
        return False

    # 1. Explicit cross-region conflict (all code-based networks + ТАНДЕР)
    #    Common streets (ул. Ленина / ул. Советская / ул. Мира) only override a region mismatch
    #    when cities match OR house numbers are also compatible (blocking Тавда Ленина 100 vs Лямбирь Ленина 40).
    if outlet1.region and outlet2.region and outlet1.region != outlet2.region:
        if _cities_compatible(85, block_street_city_match=True):
            return False
        h1, h2 = outlet1.base_house, outlet2.base_house
        houses_compatible = (not h1 or not h2 or h1 == "б/н" or h2 == "б/н" or h1 == h2)
        if houses_compatible and _streets_compatible(88):
            return False
        return True

    # 2. Same-region / one-sided-region reused-code collision (ПЯТЁРОЧКА: e.g. Ногинск vs Климовск,
    #    and distinct border-agglomeration cities with incompatible streets + distinct house numbers)
    if allow_same_region_city_conflict and outlet1.city and outlet2.city and s1 and s2:
        if not _streets_compatible(75):
            if not _cities_compatible(70, allow_border_agg=True):
                return True
            h1 = outlet1.base_house
            h2 = outlet2.base_house
            if (
                not _cities_compatible(70, allow_border_agg=False)
                and h1 and h2 and h1 != "б/н" and h2 != "б/н" and h1 != h2
            ):
                return True

    return False


def _is_auchan_geo_match(outlet1: OutletRecord, outlet2: OutletRecord) -> bool:
    """
    Geographic fallback for Auchan coverage points that lack a numeric store code in Name
    (e.g. 'Ашан Ижевск', 'Ашан Самара Дыбенко Космопорт', 'Ашан Белая Дача').
    Requires matching city (or border agglomeration) AND matching street + house (or street + km).
    """
    if outlet1.region and outlet2.region and outlet1.region != outlet2.region:
        return False
    # City / agglomeration check
    city_ok = False
    if outlet1.city and outlet2.city:
        c1, c2 = set(outlet1.city.split()), set(outlet2.city.split())
        if (c1 & c2) or (c1 & outlet2.settlements) or (c2 & outlet1.settlements) or fuzz.token_sort_ratio(outlet1.city, outlet2.city) >= 65:
            city_ok = True
        else:
            for agg in BORDER_AGGLOMERATIONS:
                if any(c in agg for c in c1) and any(c in agg for c in c2):
                    city_ok = True
                    break
    if not city_ok:
        return False
    # Street overlap check
    s1, s2 = set(outlet1.street_tokens), set(outlet2.street_tokens)
    st1 = {stem_street_token(s) for s in s1}
    st2 = {stem_street_token(s) for s in s2}
    street_ok = bool(s1 and s2 and ((s1 & s2) or (st1 & st2) or fuzz.token_sort_ratio(' '.join(s1), ' '.join(s2)) >= 75))
    if not street_ok:
        return False
    # House or km match
    has_num1 = bool(outlet1.base_house and outlet1.base_house != "б/н")
    has_num2 = bool(outlet2.base_house and outlet2.base_house != "б/н")
    if has_num1 and has_num2 and outlet1.base_house == outlet2.base_house:
        house_conflict, _ = _analyze_house_match(outlet1.full_house, outlet2.full_house)
        if not house_conflict:
            return True
    if outlet1.km and outlet2.km and outlet1.km == outlet2.km:
        return True
    return False


def _match_street_and_house(
    st1: List[str], b1: str, f1: str,
    st2: List[str], b2: str, f2: str,
) -> Tuple[bool, bool, bool, bool, bool, set, set, bool, float]:
    """
    Evaluates compatibility of a single (street_tokens, base_house, full_house) pair.
    Returns: (ok, has_num1, has_num2, base_equal, house_match, s_set1, s_set2, street_overlap, street_fuzzy)
    """
    has_num1 = bool(b1 and b1 != "б/н")
    has_num2 = bool(b2 and b2 != "б/н")
    if has_num1 and has_num2 and b1 != b2:
        return False, has_num1, has_num2, False, False, set(), set(), False, 0.0

    house_conflict, house_match = (
        _analyze_house_match(f1, f2)
        if (has_num1 and has_num2)
        else (False, f1 == f2)
    )
    if house_conflict:
        return False, has_num1, has_num2, False, False, set(), set(), False, 0.0

    base_equal = bool(has_num1 and has_num2 and b1 == b2)
    s_set1 = set(st1)
    s_set2 = set(st2)
    s_stem1 = {stem_street_token(s) for s in st1}
    s_stem2 = {stem_street_token(s) for s in st2}
    street_overlap = bool((s_set1 and s_set2 and (s_set1 & s_set2)) or (s_stem1 and s_stem2 and (s_stem1 & s_stem2)))

    street_str1 = ' '.join(st1)
    street_str2 = ' '.join(st2)
    street_fuzzy = fuzz.token_sort_ratio(street_str1, street_str2) if (street_str1 and street_str2) else 0.0

    if s_set1 and s_set2:
        stem_diff1 = s_stem1 - s_stem2
        stem_diff2 = s_stem2 - s_stem1
        if stem_diff1 and stem_diff2:
            if any('_' in t for t in stem_diff1) and any('_' in t for t in stem_diff2):
                return False, has_num1, has_num2, base_equal, house_match, s_set1, s_set2, street_overlap, street_fuzzy
            diff_str1 = ' '.join(sorted(stem_diff1))
            diff_str2 = ' '.join(sorted(stem_diff2))
            if fuzz.token_sort_ratio(diff_str1, diff_str2) < 75 and street_fuzzy < 85:
                return False, has_num1, has_num2, base_equal, house_match, s_set1, s_set2, street_overlap, street_fuzzy
        elif (bool(stem_diff1) ^ bool(stem_diff2)) and min(len(s_set1), len(s_set2)) == 1 and street_fuzzy < 65:
            if not ((stem_diff1 | stem_diff2) & STREET_OPTIONAL_TOKENS):
                return False, has_num1, has_num2, base_equal, house_match, s_set1, s_set2, street_overlap, street_fuzzy
        if not street_overlap and street_fuzzy < 75:
            return False, has_num1, has_num2, base_equal, house_match, s_set1, s_set2, street_overlap, street_fuzzy

    return True, has_num1, has_num2, base_equal, house_match, s_set1, s_set2, street_overlap, street_fuzzy


def _get_street_house_options(rec: OutletRecord) -> List[Tuple[List[str], str, str]]:
    """Returns primary plus optional (бывш. ...) and corner-side (street_tokens, base_house, full_house) pairs."""
    opts: List[Tuple[List[str], str, str]] = [(rec.street_tokens, rec.base_house, rec.full_house)]
    if rec.alt_street_tokens:
        opts.append((rec.alt_street_tokens, rec.base_house, rec.full_house))
    if rec.alt_corners:
        for c_st, c_bh, c_fh in rec.alt_corners:
            if (c_st, c_bh, c_fh) not in opts:
                opts.append((c_st, c_bh, c_fh))
    return opts


def calculate_outlet_match_score(
    outlet1: OutletRecord,
    outlet2: OutletRecord
) -> Tuple[float, bool]:
    """
    Calculates similarity between two outlets.
    Returns: (score, is_exact_match)
    """
    # 00. NATIONAL NETWORKS COVERAGE SCOPING RULE (symmetric):
    # - A national network distributor (IsVendor == 0) only matches coverage points explicitly listing it.
    # - A regular regional distributor must NOT match a purely national-network coverage point (e.g. Магнит / Перекресток / Детский мир).
    if outlet1.is_vendor != outlet2.is_vendor:
        vendor_pt = outlet1 if outlet1.is_vendor else outlet2
        distrib_pt = outlet2 if outlet1.is_vendor else outlet1
        if distrib_pt.distributor in NATIONAL_NETWORKS:
            if distrib_pt.distributor not in vendor_pt.allowed_distributors:
                return 0.0, False
        elif vendor_pt.is_national_master and distrib_pt.distributor not in vendor_pt.allowed_distributors:
            return 0.0, False
    # 0a. GLOBUS HYPERMARKET RULE
    if (
        outlet1.distributor == GLOBUS_DISTRIBUTOR
        or outlet2.distributor == GLOBUS_DISTRIBUTOR
    ):
        if not outlet1.is_vendor and not outlet2.is_vendor and outlet1.distributor != outlet2.distributor:
            return 0.0, False
        c1 = outlet1.globus_code
        c2 = outlet2.globus_code
        if c1 and c2:
            if c1 != c2:
                return 0.0, False
            # If one record has only short name & short address and the other has a full address:
            # Match into the same group, but mark as "Похожая" (STATUS_SIMILAR, 75.0%)
            if outlet1.is_globus_short != outlet2.is_globus_short:
                return 75.0, False
            # Both full or both short with same location code -> 100% IDENTICAL
            return 100.0, True
        else:
            # For new/unknown cities/locations without extracted globus_code:
            # Match by physical address + dynamic acronym / name check
            has_num1 = bool(outlet1.base_house and outlet1.base_house != "б/н")
            has_num2 = bool(outlet2.base_house and outlet2.base_house != "б/н")
            if has_num1 and has_num2 and outlet1.base_house == outlet2.base_house:
                s_set1 = set(outlet1.street_tokens)
                s_set2 = set(outlet2.street_tokens)
                street_overlap = bool(s_set1 and s_set2 and (s_set1 & s_set2))
                if street_overlap:
                    tokens1 = re.findall(r"\b[А-ЯA-Z]{3,4}\b", outlet1.name)
                    tokens2 = re.findall(r"\b[А-ЯA-Z]{3,4}\b", outlet2.name)
                    words1 = re.findall(r"[а-яa-z]{4,}", outlet1.name.lower())
                    words2 = re.findall(r"[а-яa-z]{4,}", outlet2.name.lower())
                    acronym_match = any(is_subsequence_abbreviation(t, w) for t in tokens1 for w in words2) or \
                                    any(is_subsequence_abbreviation(t, w) for t in tokens2 for w in words1)
                    token_set = fuzz.token_set_ratio(outlet1.clean_name, outlet2.clean_name)
                    if acronym_match or token_set >= NAME_SIMILAR_THRESHOLD:
                        return 100.0, True
            return 0.0, False

    # 0b. DETSKIY MIR FORMAT RULE: "ДМ", "ДМ МИНИ", "ЗОО", "РЦ" must match separately
    if (
        outlet1.distributor == DETSKIY_MIR_DISTRIBUTOR
        or outlet2.distributor == DETSKIY_MIR_DISTRIBUTOR
    ):
        if not outlet1.is_vendor and not outlet2.is_vendor and outlet1.distributor != outlet2.distributor:
            return 0.0, False
        f1 = outlet1.dm_format or extract_detskiy_mir_format(outlet1.name) or "ДМ"
        f2 = outlet2.dm_format or extract_detskiy_mir_format(outlet2.name) or "ДМ"
        if f1 != f2:
            return 0.0, False

    # 0c. DROGERI RETAIL HYBRID RULE (ДРОГЕРИ РИТЕЙЛ ООО — Улыбка Радуги / Альпари):
    # Pass 1: exact integer code match without leading zeros ('улыбка радуги0369' <-> 'Улыбка Радуги 369' / 'ЭРА take off 983')
    # Pass 2: strict address fallback (full street stems + street type + exact full_house + unique city/code) for uncoded 'Улыбка Радуги СПБ' / 'Альпари'
    if (
        outlet1.distributor == DROGERI_DISTRIBUTOR
        or outlet2.distributor == DROGERI_DISTRIBUTOR
    ):
        if not outlet1.is_vendor and not outlet2.is_vendor and outlet1.distributor != outlet2.distributor:
            return 0.0, False
        c1 = outlet1.drogeri_code
        c2 = outlet2.drogeri_code
        if c1 and c2:
            if c1 != c2:
                return 0.0, False
            if _has_code_network_region_conflict(outlet1, outlet2, c1):
                return 0.0, False
            return 100.0, True
        if (not outlet1.is_vendor and outlet1.drogeri_has_coded_v1) or (
            not outlet2.is_vendor and outlet2.drogeri_has_coded_v1
        ):
            return 0.0, False
        if not outlet1.is_vendor and not outlet2.is_vendor and (not outlet1.city or not outlet2.city):
            return 0.0, False
        has_num1 = bool(outlet1.base_house and outlet1.base_house != "б/н")
        has_num2 = bool(outlet2.base_house and outlet2.base_house != "б/н")
        if not (has_num1 and has_num2 and outlet1.base_house == outlet2.base_house):
            return 0.0, False
        house_conflict, exact_house = _analyze_house_match(outlet1.full_house, outlet2.full_house)
        if house_conflict or not exact_house:
            return 0.0, False
        if not (outlet1.drogeri_stems and outlet2.drogeri_stems and outlet1.drogeri_stems == outlet2.drogeri_stems):
            return 0.0, False
        if outlet1.street_type and outlet2.street_type and outlet1.street_type != outlet2.street_type:
            return 0.0, False
        if outlet1.city and outlet2.city:
            c_set1, c_set2 = set(outlet1.city.split()), set(outlet2.city.split())
            city_ok = bool(
                (c_set1 & c_set2)
                or (c_set1 & outlet2.settlements)
                or (c_set2 & outlet1.settlements)
                or fuzz.token_sort_ratio(outlet1.city, outlet2.city) >= 65
            )
            if not city_ok:
                for agg in BORDER_AGGLOMERATIONS:
                    if any(c in agg for c in c_set1) and any(c in agg for c in c_set2):
                        city_ok = True
                        break
            return (100.0, True) if city_ok else (0.0, False)
        if outlet1.drogeri_ambiguous_addr or outlet2.drogeri_ambiguous_addr:
            return 0.0, False
        vendor_pt = outlet1 if outlet1.is_vendor else (outlet2 if outlet2.is_vendor else None)
        if vendor_pt is not None and re.search(r'\bспб\b', vendor_pt.name.lower()):
            return 100.0, True
        return 85.0, False

    # 0. STRICT NAME + SUBNETWORK RULE for STRICT_SUBNETWORK_DISTRIBUTORS (ТАНДЕР)
    # Outlets match IF AND ONLY IF both Name and Подсеть match identically (guarded against cross-region homonyms)!
    if (
        outlet1.distributor in STRICT_SUBNETWORK_DISTRIBUTORS
        or outlet2.distributor in STRICT_SUBNETWORK_DISTRIBUTORS
    ):
        if not outlet1.is_vendor and not outlet2.is_vendor and outlet1.distributor != outlet2.distributor:
            return 0.0, False
        n1 = normalize_text(outlet1.name)
        n2 = normalize_text(outlet2.name)
        s1 = normalize_text(outlet1.subnetwork)
        s2 = normalize_text(outlet2.subnetwork)
        if n1 and s1 and n1 == n2 and s1 == s2:
            if _has_code_network_region_conflict(outlet1, outlet2, n1):
                return 0.0, False
            return 100.0, True
        return 0.0, False

    # 1. CODE + SUBNETWORK RULE for CODE_AND_SUBNETWORK_DISTRIBUTORS (ПЕРЕКРЕСТОК)
    # Outlets match IF AND ONLY IF both Store Code and Подсеть match identically!
    if (
        outlet1.distributor in CODE_AND_SUBNETWORK_DISTRIBUTORS
        or outlet2.distributor in CODE_AND_SUBNETWORK_DISTRIBUTORS
    ):
        if not outlet1.is_vendor and not outlet2.is_vendor and outlet1.distributor != outlet2.distributor:
            return 0.0, False
        c1 = outlet1.store_code
        c2 = outlet2.store_code
        s1 = normalize_text(outlet1.subnetwork)
        s2 = normalize_text(outlet2.subnetwork)
        if c1 and c2 and s1 and s2 and c1 == c2 and s1 == s2:
            return 100.0, True
        return 0.0, False

    # 2. CODE-BASED NETWORKS RULE (Атак, Ашан, Дикси, Дикси ОНЛАЙН, Лента, Метро, Пятёрочка, СОЮЗ СВ. ИОАННА ВОИНА)
    # Outlets match by store code (guarded against cross-region reused-code collisions),
    # with a strict geographic fallback for code-less Auchan coverage points.
    if (
        outlet1.distributor in CODE_BASED_NETWORKS
        or outlet2.distributor in CODE_BASED_NETWORKS
    ):
        if not outlet1.is_vendor and not outlet2.is_vendor and outlet1.distributor != outlet2.distributor:
            return 0.0, False
        c1 = outlet1.store_code
        c2 = outlet2.store_code
        # Apply 3-digit padding if matching with/within PAD_3DIGIT_CODE_NETWORKS
        if (outlet1.distributor in PAD_3DIGIT_CODE_NETWORKS or outlet2.distributor in PAD_3DIGIT_CODE_NETWORKS):
            if c1.isdigit() and len(c1) in (1, 2):
                c1 = c1.zfill(3)
            if c2.isdigit() and len(c2) in (1, 2):
                c2 = c2.zfill(3)
        if c1 and c2 and c1 == c2:
            is_p5 = (
                outlet1.distributor == PYATEROCHKA_DISTRIBUTOR
                or outlet2.distributor == PYATEROCHKA_DISTRIBUTOR
            )
            if _has_code_network_region_conflict(outlet1, outlet2, c1, allow_same_region_city_conflict=is_p5):
                return 0.0, False
            return 100.0, True
        # Geographic fallback for code-less Auchan coverage points (e.g. 'Ашан Ижевск' vs '(057) IZHEVSK')
        if (
            outlet1.is_vendor != outlet2.is_vendor
            and (outlet1.distributor == AUCHAN_DISTRIBUTOR or outlet2.distributor == AUCHAN_DISTRIBUTOR)
        ):
            vendor_pt = outlet1 if outlet1.is_vendor else outlet2
            if not vendor_pt.store_code and _is_auchan_geo_match(outlet1, outlet2):
                return 100.0, True
        return 0.0, False

    # 2. HARD RULE for other networks: If both outlets have store codes and they CONFLICT, they are different!
    if outlet1.store_code and outlet2.store_code and outlet1.store_code != outlet2.store_code:
        return 0.0, False

    # 2. Geographic checks: outlets must be at the same physical location
    # KM check: if both outlets have explicit km markers and they conflict (e.g. 7-й км vs 24-й км), reject!
    if outlet1.km and outlet2.km and outlet1.km != outlet2.km:
        return 0.0, False

    # Region guard for regular distributors when city extraction is missing on either side
    # (only when both sides have real address tokens, preserving single-location region-only stubs)
    if (
        not (outlet1.is_national or outlet2.is_national)
        and outlet1.region and outlet2.region
        and outlet1.region != outlet2.region
        and (not outlet1.city or not outlet2.city)
        and (
            (outlet1.street_tokens and outlet2.street_tokens)
            or (
                outlet1.base_house and outlet1.base_house != "б/н"
                and outlet2.base_house and outlet2.base_house != "б/н"
            )
        )
    ):
        return 0.0, False

    # 2a & 2b. House + Street check (evaluating primary pair first, then optional '(бывш. ...)' / corner-side pairs)
    best_sh = _match_street_and_house(
        outlet1.street_tokens, outlet1.base_house, outlet1.full_house,
        outlet2.street_tokens, outlet2.base_house, outlet2.full_house,
    )
    if (not best_sh[0] or not best_sh[4]) and (
        outlet1.alt_street_tokens or outlet2.alt_street_tokens or outlet1.alt_corners or outlet2.alt_corners
    ):
        opts1 = _get_street_house_options(outlet1)
        opts2 = _get_street_house_options(outlet2)
        for idx1, (st1_o, b1_o, f1_o) in enumerate(opts1):
            for idx2, (st2_o, b2_o, f2_o) in enumerate(opts2):
                if idx1 == 0 and idx2 == 0:
                    continue
                cand_sh = _match_street_and_house(st1_o, b1_o, f1_o, st2_o, b2_o, f2_o)
                if cand_sh[0]:
                    if not best_sh[0] or (cand_sh[4] and not best_sh[4]):
                        best_sh = cand_sh
                        if best_sh[4]:
                            break
            if best_sh[0] and best_sh[4]:
                break

    sh_ok, has_num1, has_num2, base_equal, house_match, s_set1, s_set2, street_overlap, street_fuzzy = best_sh
    if not sh_ok:
        return 0.0, False

    # 2c. City check: if both cities are identified, they must not conflict
    city_overlap = False
    if outlet1.city and outlet2.city:
        c_set1 = set(outlet1.city.split())
        c_set2 = set(outlet2.city.split())
        c1_flat = outlet1.city.replace('-', '').replace(' ', '')
        c2_flat = outlet2.city.replace('-', '').replace(' ', '')
        city_overlap = bool(c_set1 & c_set2) or (
            len(c1_flat) >= 5 and (c1_flat == c2_flat or sorted(outlet1.city) == sorted(outlet2.city))
        )
        city_fuzzy = fuzz.token_sort_ratio(outlet1.city, outlet2.city)

        is_border_match = False
        if not city_overlap and city_fuzzy < 65:
            # Parent city + subordinate settlement (e.g. 'г. Макеевка, пос. Угольщик' vs 'с. Угольщик',
            # 'г. Енакиево, г. Юнокоммунаровск' vs 'г. Юнокоммунаровск', 'с. Красная-Тымь' vs 'Красная Тымь с')
            same_or_unknown_reg = not (outlet1.region and outlet2.region and outlet1.region != outlet2.region)
            hyphen_part_match = same_or_unknown_reg and (
                any(c in outlet2.city.split('-') for c in c_set1 if len(c) >= 4)
                or any(c in outlet1.city.split('-') for c in c_set2 if len(c) >= 4)
            )
            if (
                base_equal
                and street_overlap
                and ((c_set1 & outlet2.settlements) or (c_set2 & outlet1.settlements) or hyphen_part_match)
            ):
                city_overlap = True
            else:
                # Check border agglomerations (Moscow / satellite cities, SPb / Leningrad Oblast)
                for agg in BORDER_AGGLOMERATIONS:
                    if any(c in agg for c in c_set1) and any(c in agg for c in c_set2):
                        if (outlet1.is_national or outlet2.is_national) and (
                            (street_overlap and base_equal) or
                            (outlet1.km and outlet2.km and outlet1.km == outlet2.km)
                        ):
                            is_border_match = True
                            city_overlap = True
                            break
                if not is_border_match:
                    return 0.0, False

    # 3. Store name, code, leading accounting ID, market unit, and legal-entity checks
    name1 = outlet1.clean_name
    name2 = outlet2.clean_name
    is_national = outlet1.is_national or outlet2.is_national

    code_match = (
        bool(outlet1.store_code) and
        bool(outlet2.store_code) and
        (outlet1.store_code == outlet2.store_code)
    )
    leading_id_match = (
        not is_national
        and bool(outlet1.leading_id)
        and bool(outlet2.leading_id)
        and (outlet1.leading_id == outlet2.leading_id)
    )

    token_set = fuzz.token_set_ratio(name1, name2) if (name1 and name2) else 0.0
    token_sort = fuzz.token_sort_ratio(name1, name2) if (name1 and name2) else 0.0

    # When both names have distinct distinguishing words (neither is a subset of the other),
    # token_sort reflects the true similarity (avoiding false matches from shared chain/city prefixes)
    w1 = set(name1.split())
    w2 = set(name2.split())
    if w1 - w2 and w2 - w1:
        name_score = token_sort
    else:
        name_score = max(token_set, token_sort)

    # Without store codes: if physical location is incomplete (missing house, missing street, or unverified city),
    # different-named stores cannot be assumed to be identical/similar. They require high name similarity (>= 90).
    has_real_house = base_equal
    has_real_street = bool(s_set1 and s_set2 and (street_overlap or street_fuzzy >= 85))
    has_real_city = bool(outlet1.city and outlet2.city and city_overlap)
    has_real_km = bool(outlet1.km and outlet2.km and outlet1.km == outlet2.km)
    addresses_identical = bool(
        outlet1.address
        and outlet2.address
        and outlet1.address == outlet2.address
        and (has_real_house or has_real_km)
    )
    location_without_city = bool((not outlet1.city or not outlet2.city) and has_real_street and has_real_house)

    is_complete_location = bool(
        addresses_identical or
        (has_real_house and has_real_street and (has_real_city or location_without_city)) or
        (has_real_km and street_overlap and (has_real_house or has_real_city))
    )

    # For regular distributors, short 1-2 char codes (e.g. №1, №2, №7) require at least matching city+street
    # so generic numbers never merge across unrelated streets or cities.
    if not is_national and code_match and len(outlet1.store_code) <= 2 and not is_complete_location:
        if not (has_real_city and has_real_street):
            code_match = False

    # Market stall / warehouse / container / pavilion unit conflict guard
    # (e.g. 'Викалина 3 ряд 38 склад' vs 'ряд 3 склад 22', 'пав. 34' vs 'пав. 50', 'сек 701' vs 'сек 116')
    if not is_national and outlet1.market_units and outlet2.market_units and not leading_id_match:
        for u_type in outlet1.market_units.keys() & outlet2.market_units.keys():
            if outlet1.market_units[u_type].isdisjoint(outlet2.market_units[u_type]):
                return 0.0, False

    if code_match or leading_id_match:
        score = 100.0
    else:
        score = name_score

    # 4. Determine whether it is an exact (identical) or similar match:
    # Build address-word sets once for regular distributors (used for FIO, address-in-name, and legal checks)
    addr_words = set()
    city_words = set()
    house_tokens = set()
    rem1: List[str] = []
    rem2: List[str] = []
    addr_in_n1 = set()
    addr_in_n2 = set()
    legal_conflict = False
    matched_via_legal = False

    if not is_national:
        for o in (outlet1, outlet2):
            if o.city:
                c_parts = [p for p in _FIO_SPLIT_RE.split(o.city) if p]
                addr_words.update(c_parts)
                city_words.update(c_parts)
            for s_tok in o.settlements:
                s_parts = [p for p in _FIO_SPLIT_RE.split(s_tok) if p]
                addr_words.update(s_parts)
                city_words.update(s_parts)
            for st in o.street_tokens + o.alt_street_tokens:
                addr_words.add(st)
                if '_' in st:
                    addr_words.update(st.split('_'))
                elif '-' in st:
                    addr_words.update(p for p in st.split('-') if p)
            for c_st, c_bh, c_fh in o.alt_corners:
                addr_words.update(c_st)
                if c_bh and c_bh != "б/н":
                    house_tokens.add(c_bh)
                if c_fh and c_fh != "б/н":
                    house_tokens.add(c_fh)
                    house_tokens.update(_ALNUM_PART_RE.findall(c_fh))
            for dm in _DIST_ADDR_REGION_RE.finditer(o.address.lower().replace('ё', 'е')):
                dw = dm.group(1) or dm.group(2)
                if dw:
                    addr_words.update(p for p in dw.split('-') if p)
            if o.base_house and o.base_house != "б/н":
                house_tokens.add(o.base_house)
            if o.full_house and o.full_house != "б/н":
                house_tokens.add(o.full_house)
                house_tokens.update(_ALNUM_PART_RE.findall(o.full_house))

        addr_stems = {stem_street_token(w) for w in addr_words if len(w) >= 3}

        def _extract_corp_entity_words(raw_name: str) -> set:
            rn = raw_name.lower().replace('ё', 'е')
            words = set()
            for cm in _CORP_NAME_RE.finditer(rn):
                cw = cm.group(1) or cm.group(2)
                if cw:
                    for part in cw.split('-'):
                        if len(part) >= 2 and part not in _ADDR_NAME_NOISE and part not in LEGAL_FORMS:
                            words.add(part)
            return words

        corp_words_1 = _extract_corp_entity_words(outlet1.name)
        corp_words_2 = _extract_corp_entity_words(outlet2.name)
        shared_corp_words = corp_words_1 & corp_words_2

        def _split_addr_tokens(clean_n: str) -> Tuple[List[str], set]:
            kept, removed = [], set()
            tokens = clean_n.split()
            for idx, w in enumerate(tokens):
                if w in shared_corp_words:
                    kept.append(w)
                elif (
                    w in _ADDR_NAME_NOISE
                    or w in addr_words
                    or w in house_tokens
                    or (len(w) >= 3 and stem_street_token(w) in addr_stems)
                ):
                    removed.add(w)
                elif (
                    idx == 0
                    and 2 <= len(w) <= 4
                    and w.isalpha()
                    and any(ct.startswith(w) and len(ct) > len(w) for ct in city_words)
                ):
                    # Abbreviated leading city prefixes like 'вл' (владикавказ), 'моз' (моздок), 'мич' (мичурино)
                    removed.add(w)
                elif (w.isdigit() and len(w) == 6) or len(w) < 2:
                    removed.add(w)
                else:
                    kept.append(w)
            return kept, removed

        rem1, addr_in_n1 = _split_addr_tokens(name1)
        rem2, addr_in_n2 = _split_addr_tokens(name2)

        # Effective legal entity comparison (using Юридическое название when available, falling back to explicit corp name)
        eff_l1 = outlet1.clean_legal
        eff_l2 = outlet2.clean_legal
        if eff_l1 and not eff_l2 and corp_words_2:
            eff_l2 = ' '.join(sorted(corp_words_2))
        elif eff_l2 and not eff_l1 and corp_words_1:
            eff_l1 = ' '.join(sorted(corp_words_1))
        if eff_l1 and not eff_l2 and outlet2.fio_key:
            eff_l2 = ' '.join(sorted(outlet2.fio_tokens))
        elif eff_l2 and not eff_l1 and outlet1.fio_key:
            eff_l1 = ' '.join(sorted(outlet1.fio_tokens))

        if eff_l1 and eff_l2:
            lf1 = outlet1.legal_fio_key or outlet1.fio_key
            lf2 = outlet2.legal_fio_key or outlet2.fio_key
            same_legal = bool(
                lf1 and lf2 and (lf1[0] == lf2[0] or fuzz.ratio(lf1[0], lf2[0]) >= 84)
            )
            # Full FIO on one side vs abbreviated surname + initials/shop noise on the other (e.g. 'Павлова Н.С.' vs 'ИП Павлова Наталья Сергеевна')
            if not same_legal and lf1 and not lf2:
                same_legal = any(
                    len(w) >= 3 and (normalize_surname(w) == lf1[0] or fuzz.ratio(normalize_surname(w), lf1[0]) >= 88)
                    for w in eff_l2.split()
                )
            elif not same_legal and lf2 and not lf1:
                same_legal = any(
                    len(w) >= 3 and (normalize_surname(w) == lf2[0] or fuzz.ratio(normalize_surname(w), lf2[0]) >= 88)
                    for w in eff_l1.split()
                )
            # LLC acronym / contraction match (e.g. 'МК' vs 'Мир косметики', 'РЦСУ' vs 'Региональный Центр Сервисных Услуг', 'Комцентр' vs 'Коммерческий центр')
            if not same_legal and not (lf1 and lf2):
                def _matches_acronym_or_contraction(short_w: str, word_lists: List[List[str]]) -> bool:
                    for wl in word_lists:
                        if len(wl) < 2:
                            continue
                        init = ''.join(w[0] for w in wl if w)
                        joined = ''.join(wl)
                        if short_w == init or (
                            len(short_w) >= 5 and short_w[:3] == joined[:3] and is_subsequence_abbreviation(short_w, joined)
                        ):
                            return True
                    return False

                ew1, ew2 = eff_l1.split(), eff_l2.split()
                if len(ew1) == 1 and _matches_acronym_or_contraction(ew1[0], [ew2, rem2]):
                    same_legal = True
                elif len(ew2) == 1 and _matches_acronym_or_contraction(ew2[0], [ew1, rem1]):
                    same_legal = True
            if not same_legal:
                l_sim = fuzz.token_set_ratio(eff_l1, eff_l2)
                if l_sim < 50:
                    legal_conflict = True
                elif lf1 and lf2:
                    # Both legal names are full FIOs with distinct surnames (< 84% ratio) -> conflict even if patronymic matches
                    legal_conflict = True

        # Legal-entity recall boost at exact complete physical address (e.g. Name='Офис'/'Договор реализации'/'Транспортная 17а')
        if not code_match and not leading_id_match and score < NAME_SIMILAR_THRESHOLD and is_complete_location and has_real_house and not legal_conflict:
            l1 = outlet1.clean_legal
            l2 = outlet2.clean_legal
            n1_has_explicit_entity = bool(outlet1.fio_key or _EXPLICIT_ENTITY_MARKER_RE.search(outlet1.name.lower()))
            n2_has_explicit_entity = bool(outlet2.fio_key or _EXPLICIT_ENTITY_MARKER_RE.search(outlet2.name.lower()))
            rem1_str = ' '.join(rem1)
            rem2_str = ' '.join(rem2)
            rem1_non_gen = [w for w in rem1 if w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
            rem2_non_gen = [w for w in rem2 if w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]

            best_leg_score = 0.0
            # (a) Cross-match legal1 vs name2 / rem2 (e.g. 'Офис' [ООО Рассмед-сервис] vs 'Россмед-сервис ООО',
            #     or 'Договор реализации' [ИП Лепихина Лариса Петровна] vs 'Лепихина Л.П. ИП Народный бульвар 101')
            if l1 and name2 and (not n1_has_explicit_entity or not rem1 or (set(l1.split()) & set(name1.split()))):
                if outlet1.legal_fio_key and outlet2.fio_key and outlet1.legal_fio_key == outlet2.fio_key:
                    best_leg_score = 100.0
                elif (
                    outlet1.legal_fio_key and not outlet2.fio_key
                    and len(rem2_non_gen) == 1 and len(rem2_non_gen[0]) >= 4
                    and normalize_surname(rem2_non_gen[0]) == outlet1.legal_fio_key[0]
                ):
                    best_leg_score = 100.0
                else:
                    s_cross = fuzz.token_sort_ratio(l1, rem2_str) if rem2_str else 0.0
                    s_full = fuzz.token_sort_ratio(l1, name2)
                    best_leg_score = max(best_leg_score, s_cross, s_full)
                    # Exact brand-subset match (e.g. legal='тс командор' inside rem2='командор208 тс командор лес'
                    # or glued brand+digits 'командор121')
                    if best_leg_score < 90.0 and not outlet1.legal_fio_key and not outlet2.fio_key:
                        l1_w = l1.split()
                        l1_brand = [w for w in l1_w if len(w) >= 4 and w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
                        rem2_alpha = set(rem2) | {re.sub(r'\d+$', '', w) for w in rem2 if w and w[-1].isdigit() and len(w) >= 5}
                        if l1_brand and (
                            set(l1_w) <= rem2_alpha
                            or (len(l1_brand) == 1 and len(l1_brand[0]) >= 6 and l1_brand[0] in rem2_alpha)
                        ):
                            best_leg_score = 90.0
            # (b) Cross-match legal2 vs name1 / rem1
            if l2 and name1 and (not n2_has_explicit_entity or not rem2 or (set(l2.split()) & set(name2.split()))):
                if outlet2.legal_fio_key and outlet1.fio_key and outlet2.legal_fio_key == outlet1.fio_key:
                    best_leg_score = 100.0
                elif (
                    outlet2.legal_fio_key and not outlet1.fio_key
                    and len(rem1_non_gen) == 1 and len(rem1_non_gen[0]) >= 4
                    and normalize_surname(rem1_non_gen[0]) == outlet2.legal_fio_key[0]
                ):
                    best_leg_score = 100.0
                else:
                    s_cross = fuzz.token_sort_ratio(l2, rem1_str) if rem1_str else 0.0
                    s_full = fuzz.token_sort_ratio(l2, name1)
                    best_leg_score = max(best_leg_score, s_cross, s_full)
                    if best_leg_score < 90.0 and not outlet2.legal_fio_key and not outlet1.fio_key:
                        l2_w = l2.split()
                        l2_brand = [w for w in l2_w if len(w) >= 4 and w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
                        rem1_alpha = set(rem1) | {re.sub(r'\d+$', '', w) for w in rem1 if w and w[-1].isdigit() and len(w) >= 5}
                        if l2_brand and (
                            set(l2_w) <= rem1_alpha
                            or (len(l2_brand) == 1 and len(l2_brand[0]) >= 6 and l2_brand[0] in rem1_alpha)
                        ):
                            best_leg_score = 90.0
            # (c) Legal1 vs Legal2 when at least one Name actually reflects the legal entity and neither has a conflicting FIO/corp
            if l1 and l2:
                l1_toks = {w for w in l1.split() if len(w) >= 3}
                l2_toks = {w for w in l2.split() if len(w) >= 3}
                n1_matches_l1 = bool(l1_toks & set(name1.split())) or bool(
                    outlet1.fio_key and outlet1.legal_fio_key
                    and (outlet1.fio_key[0] == outlet1.legal_fio_key[0] or fuzz.ratio(outlet1.fio_key[0], outlet1.legal_fio_key[0]) >= 84)
                )
                n2_matches_l2 = bool(l2_toks & set(name2.split())) or bool(
                    outlet2.fio_key and outlet2.legal_fio_key
                    and (outlet2.fio_key[0] == outlet2.legal_fio_key[0] or fuzz.ratio(outlet2.fio_key[0], outlet2.legal_fio_key[0]) >= 84)
                )
                distinct_fio_in_names = bool(
                    outlet1.fio_key and outlet2.fio_key
                    and outlet1.fio_key[0] != outlet2.fio_key[0]
                    and fuzz.ratio(outlet1.fio_key[0], outlet2.fio_key[0]) < 84
                )
                if (n1_matches_l1 or n2_matches_l2) and not distinct_fio_in_names:
                    # Also ensure the non-matching side doesn't explicitly belong to a DIFFERENT legal entity in Name
                    other_conflict = (
                        (not n1_matches_l1 and n1_has_explicit_entity and not (l1_toks & set(name1.split())))
                        or (not n2_matches_l2 and n2_has_explicit_entity and not (l2_toks & set(name2.split())))
                    )
                    if not other_conflict:
                        if outlet1.legal_fio_key and outlet1.legal_fio_key == outlet2.legal_fio_key:
                            best_leg_score = 100.0
                        elif (
                            outlet1.legal_fio_key and not outlet2.legal_fio_key
                            and len(l2_toks) == 1 and normalize_surname(next(iter(l2_toks))) == outlet1.legal_fio_key[0]
                        ) or (
                            outlet2.legal_fio_key and not outlet1.legal_fio_key
                            and len(l1_toks) == 1 and normalize_surname(next(iter(l1_toks))) == outlet2.legal_fio_key[0]
                        ):
                            best_leg_score = 100.0
                        else:
                            ls = fuzz.token_sort_ratio(l1, l2)
                            if ls >= 90:
                                best_leg_score = max(best_leg_score, ls)

            if best_leg_score >= 85.0:
                matched_via_legal = True
                name_score = best_leg_score
                score = best_leg_score

        # Compound brand spacing match at exact complete physical address
        # (e.g. 'ФудЭкспорт ООО' <-> 'Фуд Экспорт ООО', 'СБЕРКОРЗИНА ООО' <-> 'ООО Сбер Корзина')
        if (
            not code_match and not leading_id_match and not matched_via_legal
            and score < NAME_SIMILAR_THRESHOLD
            and is_complete_location and has_real_house and not legal_conflict
            and not (outlet1.fio_key and outlet2.fio_key)
        ):
            rb1 = [w for w in rem1 if w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
            rb2 = [w for w in rem2 if w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
            if rb1 and rb2:
                j1 = ''.join(rb1)
                j2 = ''.join(rb2)
                if len(j1) >= 7 and j1 == j2:
                    name_score = 100.0
                    score = 100.0
                elif (len(rb2) >= 2 and len(j2) >= 7 and j2 in rb1) or (len(rb1) >= 2 and len(j1) >= 7 and j1 in rb2):
                    name_score = 90.0
                    score = 90.0

    # Family re-registration / missing-patronymic FIO match at exact same complete physical address + full house
    if not is_national and is_complete_location and has_real_house and house_match:
        if outlet1.fio_key is not None and outlet1.fio_key == outlet2.fio_key:
            return 100.0, True
        if _is_fio_missing_patronymic_match(outlet1, outlet2):
            return 100.0, True

    if not code_match and not leading_id_match:
        if not is_complete_location:
            if name_score < 90:
                return 0.0, False

        # Distinct-surname FIO guard: reject fuzzy collisions of different people sharing a patronymic
        # (e.g. 'Кямалова Наталья Викторовна' vs 'Степанова Татьяна Викторовна') unless they share a real shop brand
        if not is_national and not matched_via_legal and name_score >= NAME_SIMILAR_THRESHOLD:
            if (
                outlet1.fio_key is not None
                and outlet2.fio_key is not None
                and outlet1.fio_key[0] != outlet2.fio_key[0]
                and fuzz.ratio(outlet1.fio_key[0], outlet2.fio_key[0]) < 84
            ):
                brand1 = [w for w in rem1 if w not in outlet1.fio_tokens and w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
                brand2 = [w for w in rem2 if w not in outlet2.fio_tokens and w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
                shared_brand = bool(set(brand1) & set(brand2)) or (
                    bool(brand1) and bool(brand2) and fuzz.token_set_ratio(' '.join(brand1), ' '.join(brand2)) >= 75
                )
                if not shared_brand:
                    return 0.0, False

        # Guard against different legal entities matching solely because both Name fields repeat the shared address
        if not is_national and not matched_via_legal and name_score >= NAME_SIMILAR_THRESHOLD:
            # If one name was a subset of the other ONLY via shared address tokens (e.g. 'нальчик' in 'альфа плюс нальчик...'),
            # do not let token_set_ratio inflate score to 100%; fall back to token_sort_ratio.
            if (addr_in_n1 & addr_in_n2) and (not rem1 or not rem2) and (rem1 or rem2):
                if not (w1 - w2) or not (w2 - w1):
                    name_score = token_sort
                    score = name_score
                    if score < NAME_SIMILAR_THRESHOLD:
                        return 0.0, False
            # Trigger rejection when BOTH names contained shared address tokens AND both have real non-address entity words left
            if (addr_in_n1 & addr_in_n2) and rem1 and rem2:
                if len(rem1) == 1 and len(rem2) == 1:
                    # Single-word surname/entity remainder: require normalized surname equality or >= 78% char ratio
                    # (blocks rhyming surnames like 'Макарьева' vs 'Лазарева' = 58.8% while keeping minor typos)
                    if normalize_surname(rem1[0]) != normalize_surname(rem2[0]) and fuzz.ratio(rem1[0], rem2[0]) < 78:
                        return 0.0, False
                else:
                    real_sim = fuzz.token_set_ratio(' '.join(rem1), ' '.join(rem2))
                    if real_sim < 50:
                        return 0.0, False

    # Legal-entity conflict handling (P2):
    # - If Names matched only via address/generic words (no shared non-generic signboard) and legal entities conflict -> reject
    # - If Names share a real signboard (e.g. 'Вл Гастроном Халва', 'Нальчик Марсель', 'Малинка №584') -> downgrade Одинаковая -> Похожая
    if not is_national and legal_conflict and not matched_via_legal:
        real_brand1 = [w for w in rem1 if w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
        real_brand2 = [w for w in rem2 if w not in _GENERIC_ENTITY_WORDS and not w.isdigit()]
        if not code_match and not leading_id_match and (not real_brand1 or not real_brand2):
            return 0.0, False

    if is_national:
        # If physical location is incomplete (e.g. missing street or house),
        # even with identical/high name similarity, mark as "Похожая" (STATUS_SIMILAR, 75.0%)
        if not is_complete_location and not code_match:
            return 75.0, False
        # For national networks: code match or high name match (>=90) with complete location -> exact
        is_exact = (code_match or name_score >= 90)
    else:
        # For regular distributors:
        if not is_complete_location and not code_match and not leading_id_match:
            return 75.0, False
        # Exact match requires name similarity >= 95, same full house, and no legal-entity conflict.
        is_exact = (name_score >= NAME_EXACT_THRESHOLD) and house_match and not legal_conflict
        if matched_via_legal and is_exact:
            # Cross-legal match with exact legal/FIO match and exact full house can be IDENTICAL only if names don't conflict
            if rem1 and rem2 and fuzz.token_set_ratio(' '.join(rem1), ' '.join(rem2)) < 50:
                is_exact = False

    # Ensure Similarity % stays strictly below NAME_EXACT_THRESHOLD whenever status is "Похожая"
    if not is_exact and score >= NAME_EXACT_THRESHOLD:
        if not house_match or legal_conflict:
            score = min(score, 85.0)
        elif code_match or leading_id_match:
            score = max(min(name_score, 90.0), 75.0)
        else:
            score = min(score, 90.0)

    return score, is_exact


def _extract_guard_surname(rec: OutletRecord) -> str:
    """Extracts normalized surname from full FIO, legal FIO, or surname+initials ('Багирова Х.С.К.')."""
    if rec.fio_key:
        return rec.fio_key[0]
    if rec.legal_fio_key:
        return rec.legal_fio_key[0]
    m = _IP_INIT_SURNAME_RE.search(rec.name)
    if m and m.group(1).lower() not in NON_SURNAME_WORDS:
        return normalize_surname(m.group(1))
    return ""


def _has_hard_conflict(o1: OutletRecord, o2: OutletRecord) -> bool:
    """
    Returns True if two non-national outlets have any hard geographic, code, market-unit,
    or surname/legal-entity conflict that forbids placing them in the same group.
    """
    if o1.is_national or o2.is_national or o1.is_national_master or o2.is_national_master:
        return True
    if o1.store_code and o2.store_code and o1.store_code != o2.store_code:
        return True
    if o1.km and o2.km and o1.km != o2.km:
        return True
    sh_matched = False
    for st1_o, b1_o, f1_o in _get_street_house_options(o1):
        has_n1 = bool(b1_o and b1_o != "б/н")
        if not has_n1 or not st1_o:
            continue
        s_set1 = set(st1_o)
        s_stem1 = {stem_street_token(s) for s in st1_o}
        for st2_o, b2_o, f2_o in _get_street_house_options(o2):
            has_n2 = bool(b2_o and b2_o != "б/н")
            if not has_n2 or b1_o != b2_o or not st2_o:
                continue
            house_conflict, _ = _analyze_house_match(f1_o, f2_o)
            if house_conflict:
                continue
            s_set2 = set(st2_o)
            s_stem2 = {stem_street_token(s) for s in st2_o}
            if (s_set1 & s_set2) or (s_stem1 & s_stem2):
                sh_matched = True
                break
        if sh_matched:
            break
    if not sh_matched:
        return True
    if o1.city and o2.city:
        c1, c2 = set(o1.city.split()), set(o2.city.split())
        if not (c1 & c2) and fuzz.token_sort_ratio(o1.city, o2.city) < 65:
            if not ((c1 & o2.settlements) or (c2 & o1.settlements)):
                return True
    elif o1.region and o2.region and o1.region != o2.region:
        return True
    if o1.market_units and o2.market_units:
        for u_type in o1.market_units.keys() & o2.market_units.keys():
            if o1.market_units[u_type].isdisjoint(o2.market_units[u_type]):
                return True
    s1 = _extract_guard_surname(o1)
    s2 = _extract_guard_surname(o2)
    if s1 and s2 and s1 != s2 and fuzz.ratio(s1, s2) < 84:
        # Allow different IPs only when their Names share an explicit non-generic, non-address shop signboard
        addr_noise = _ADDR_NAME_NOISE | _GENERIC_ENTITY_WORDS | {'оглы', 'кызы'} | set(o1.city.split()) | set(o2.city.split()) | set(o1.street_tokens) | set(o2.street_tokens)
        b1_toks = {w for w in o1.clean_name.split() if len(w) >= 3 and w not in addr_noise and w not in o1.fio_tokens and not w.isdigit()}
        b2_toks = {w for w in o2.clean_name.split() if len(w) >= 3 and w not in addr_noise and w not in o2.fio_tokens and not w.isdigit()}
        if not (b1_toks & b2_toks):
            return True
    return False


class OutletsDeduplicator:
    """Executes the deduplication and grouping workflow."""

    def __init__(self, records: List[OutletRecord]):
        self.records = records
        self.master_records: List[OutletRecord] = []
        self.distrib_records: List[OutletRecord] = []

        for r in records:
            if r.is_vendor == 1:
                self.master_records.append(r)
            else:
                self.distrib_records.append(r)

        # Auto-detect umbrella/placeholder Юридическое название per distributor
        # (e.g. 'ООО "МАК-ИНВЕСТ"' on ДИСТРИБЬЮТОР ООО or 'ООО "РЕЗЕРВ"' on СИРИУС used across unrelated IPs/LLCs)
        dist_legal_rows: Dict[Tuple[str, str], List[OutletRecord]] = defaultdict(list)
        for d in self.distrib_records:
            if d.clean_legal and not d.is_national:
                dist_legal_rows[(d.distributor, d.clean_legal)].append(d)

        for (dist, cl), recs in dist_legal_rows.items():
            if len(recs) < 5:
                continue
            cl_words = {w for w in cl.split() if len(w) >= 3}
            disagree_entity_cnt = 0
            for d in recs:
                n_words = set(d.clean_name.split())
                has_other_entity = bool(d.fio_key or _EXPLICIT_ENTITY_MARKER_RE.search(d.name.lower()))
                if has_other_entity and not (cl_words & n_words):
                    disagree_entity_cnt += 1
            if disagree_entity_cnt / len(recs) >= 0.6:
                for d in recs:
                    d.clean_legal = ""
                    d.legal_fio_key = None

        # Precompute address ambiguity for ДРОГЕРИ РИТЕЙЛ ООО (Pass 2 no-city address fallback):
        # Block city-less matching whenever (street_stems, base_house) spans >1 city in v1
        # or >1 distinct v0 store code with compatible street type.
        drog_v1_recs = [m for m in self.master_records if DROGERI_DISTRIBUTOR in m.allowed_distributors]
        drog_v0_recs = [d for d in self.distrib_records if d.distributor == DROGERI_DISTRIBUTOR]
        if drog_v1_recs and drog_v0_recs:
            drog_v1_cities: Dict[Tuple[frozenset, str], set] = defaultdict(set)
            drog_v1_coded = set()
            for m in drog_v1_recs:
                if m.drogeri_code:
                    drog_v1_coded.add(m.drogeri_code)
                if m.base_house and m.base_house != "б/н" and m.drogeri_stems:
                    drog_v1_cities[(m.drogeri_stems, m.base_house)].add(m.city or "?")

            drog_v0_codes: Dict[Tuple[frozenset, str], set] = defaultdict(set)
            for d in drog_v0_recs:
                if (
                    not d.city
                    and d.base_house and d.base_house != "б/н"
                    and d.drogeri_stems
                    and (not d.drogeri_code or d.drogeri_code not in drog_v1_coded)
                ):
                    drog_v0_codes[(d.drogeri_stems, d.base_house)].add((d.drogeri_code, d.street_type))

            for m in drog_v1_recs:
                if m.base_house and m.base_house != "б/н" and m.drogeri_stems:
                    if len(drog_v1_cities.get((m.drogeri_stems, m.base_house), set())) > 1:
                        m.drogeri_ambiguous_addr = True

            for d in drog_v0_recs:
                if d.drogeri_code and d.drogeri_code in drog_v1_coded:
                    d.drogeri_has_coded_v1 = True
                if not d.city and d.base_house and d.base_house != "б/н" and d.drogeri_stems:
                    key = (d.drogeri_stems, d.base_house)
                    if len(drog_v1_cities.get(key, set())) > 1:
                        d.drogeri_ambiguous_addr = True
                        continue
                    for other_code, other_stt in drog_v0_codes.get(key, set()):
                        if other_code != d.drogeri_code and (
                            not d.street_type or not other_stt or d.street_type == other_stt
                        ):
                            d.drogeri_ambiguous_addr = True
                            break

    def run(self, include_similarity: bool = False) -> List[Tuple[Any, ...]]:
        """
        Runs the full deduplication pipeline.
        Returns a list of output tuples:
          - If include_similarity is False: (Итоговый ID, Статус, raw_row)
          - If include_similarity is True: (Итоговый ID, Статус, raw_row, Similarity_Score)
        """
        # Step 1: Index master records (IsVendor = 1)
        master_index = defaultdict(list)
        for m_idx, m_rec in enumerate(self.master_records):
            for key in m_rec.blocking_keys:
                master_index[key].append(m_idx)

        # Step 2: Match distributor records against master records
        # master_matches: maps master_record index -> list of (distrib_record, status, score)
        master_matches: Dict[int, List[Tuple[OutletRecord, str, float]]] = defaultdict(list)
        unmatched_distrib: List[OutletRecord] = []

        for d_rec in self.distrib_records:
            best_master_idx: Optional[int] = None
            best_score = 0.0
            best_status = ""

            # Retrieve candidate master records
            candidates = set()
            for key in d_rec.blocking_keys:
                if key in master_index:
                    candidates.update(master_index[key])

            for m_idx in candidates:
                m_rec = self.master_records[m_idx]
                score, is_exact = calculate_outlet_match_score(d_rec, m_rec)

                if score >= NAME_SIMILAR_THRESHOLD and score > best_score:
                    best_score = score
                    best_master_idx = m_idx
                    best_status = STATUS_IDENTICAL if is_exact else STATUS_SIMILAR

            if best_master_idx is not None:
                master_matches[best_master_idx].append((d_rec, best_status, best_score))
            else:
                unmatched_distrib.append(d_rec)

        # Step 2b: Attach exact regular distributor twins & same-code Auchan twins to their matched master group
        if master_matches and unmatched_distrib:
            matched_d_index: Dict[Tuple[str, str], List[Tuple[int, OutletRecord, str]]] = defaultdict(list)
            auchan_code_to_master: Dict[str, int] = {}
            for m_idx, d_list in master_matches.items():
                m_rec = self.master_records[m_idx]
                if m_rec.is_national_master:
                    if AUCHAN_DISTRIBUTOR in m_rec.allowed_distributors:
                        for d_rec, _, _ in d_list:
                            if d_rec.distributor == AUCHAN_DISTRIBUTOR and d_rec.store_code:
                                auchan_code_to_master.setdefault(d_rec.store_code, m_idx)
                    continue
                for d_rec, d_status, _ in d_list:
                    if d_rec.is_national:
                        continue
                    for key in d_rec.blocking_keys:
                        if key[1] not in ("name", "empty"):
                            matched_d_index[key].append((m_idx, d_rec, d_status))

            still_unmatched: List[OutletRecord] = []
            for u_rec in unmatched_distrib:
                if u_rec.is_national:
                    if (
                        u_rec.distributor == AUCHAN_DISTRIBUTOR
                        and u_rec.store_code
                        and u_rec.store_code in auchan_code_to_master
                    ):
                        target_m = auchan_code_to_master[u_rec.store_code]
                        if not _has_code_network_region_conflict(u_rec, self.master_records[target_m], u_rec.store_code):
                            master_matches[target_m].append((u_rec, STATUS_IDENTICAL, 100.0))
                            continue
                    still_unmatched.append(u_rec)
                    continue
                attached_m_idx: Optional[int] = None
                attached_score = 0.0
                seen_m = set()
                for key in u_rec.blocking_keys:
                    if key[1] in ("name", "empty") or key not in matched_d_index:
                        continue
                    for m_idx, d_rec, _ in matched_d_index[key]:
                        if m_idx in seen_m:
                            continue
                        sc, is_ex = calculate_outlet_match_score(u_rec, d_rec)
                        u_fio = u_rec.fio_key or u_rec.legal_fio_key
                        d_fio = d_rec.fio_key or d_rec.legal_fio_key
                        same_exact_fio = bool(
                            u_fio and d_fio and u_fio == d_fio
                            and u_rec.full_house and u_rec.full_house != "б/н"
                            and u_rec.full_house == d_rec.full_house
                        )
                        if ((is_ex and sc >= NAME_EXACT_THRESHOLD) or (same_exact_fio and sc >= 85.0)) and sc > attached_score:
                            m_rec = self.master_records[m_idx]
                            if not _has_hard_conflict(u_rec, m_rec):
                                seen_m.add(m_idx)
                                attached_m_idx = m_idx
                                attached_score = sc
                if attached_m_idx is not None:
                    master_matches[attached_m_idx].append((u_rec, STATUS_SIMILAR, 90.0))
                else:
                    still_unmatched.append(u_rec)
            unmatched_distrib = still_unmatched

        # Step 3: Match remaining distributor records among themselves
        # Disable name-only blocking key for multi-location regular (distributor, clean_name) pairs
        # so empty/partial records never attach randomly to one of multiple real stores.
        name_locs: Dict[Tuple[str, str], Dict[str, set]] = {}
        relevant_names = set()
        for d_rec in self.distrib_records:
            if d_rec.is_national or not d_rec.clean_name:
                continue
            if not any(k_type == "name" for _, k_type in d_rec.blocking_keys):
                continue
            pair = (d_rec.distributor, d_rec.clean_name)
            relevant_names.add(d_rec.clean_name)
            entry = name_locs.setdefault(pair, {"cities": set(), "streets": set(), "houses": set()})
            if d_rec.city:
                entry["cities"].add(d_rec.city)
            if d_rec.street_tokens:
                entry["streets"].add(frozenset(stem_street_token(s) for s in d_rec.street_tokens))
            if d_rec.base_house and d_rec.base_house != "б/н":
                entry["houses"].add(d_rec.base_house)

        if relevant_names:
            for m_rec in self.master_records:
                if m_rec.clean_name not in relevant_names:
                    continue
                for dist in m_rec.allowed_distributors:
                    entry = name_locs.get((dist, m_rec.clean_name))
                    if entry is None:
                        continue
                    if m_rec.city:
                        entry["cities"].add(m_rec.city)
                    if m_rec.street_tokens:
                        entry["streets"].add(frozenset(stem_street_token(s) for s in m_rec.street_tokens))
                    if m_rec.base_house and m_rec.base_house != "б/н":
                        entry["houses"].add(m_rec.base_house)

        ambiguous_name_keys = {
            f"name_{dist}_{cname}"
            for (dist, cname), locs in name_locs.items()
            if _has_conflicting_locations(locs)
        }

        # Sort unmatched_distrib so full-address records become group leaders before partial, empty, or short records
        unmatched_distrib.sort(key=_address_completeness_rank)

        dist_index = defaultdict(list)
        for u_idx, d_rec in enumerate(unmatched_distrib):
            for key in d_rec.blocking_keys:
                if key[1] == "name" and key[0] in ambiguous_name_keys:
                    continue
                dist_index[key].append(u_idx)

        dist_groups: List[List[Tuple[OutletRecord, str, float]]] = []
        visited_dist_indices = set()

        for u_idx, d_rec in enumerate(unmatched_distrib):
            if u_idx in visited_dist_indices:
                continue

            visited_dist_indices.add(u_idx)
            current_group: List[Tuple[OutletRecord, str, float]] = []

            # Find candidates
            candidates = set()
            for key in d_rec.blocking_keys:
                if key[1] == "name" and key[0] in ambiguous_name_keys:
                    continue
                if key in dist_index:
                    for cand_idx in dist_index[key]:
                        if cand_idx not in visited_dist_indices:
                            candidates.add(cand_idx)

            # Sort candidates so more complete addresses are evaluated first
            sorted_candidates = sorted(
                candidates,
                key=lambda idx: _address_completeness_rank(unmatched_distrib[idx])
            )
            matched_cands: List[Tuple[OutletRecord, str, float]] = []
            for cand_idx in sorted_candidates:
                cand_rec = unmatched_distrib[cand_idx]

                # Constraint: National networks only match within the SAME distributor
                if d_rec.is_national:
                    if cand_rec.distributor != d_rec.distributor:
                        continue
                else:
                    # Regular distributors can match with other regular distributors,
                    # but never with national networks
                    if cand_rec.is_national:
                        continue

                score, is_exact = calculate_outlet_match_score(d_rec, cand_rec)
                if score >= NAME_SIMILAR_THRESHOLD:
                    visited_dist_indices.add(cand_idx)
                    cand_status = STATUS_IDENTICAL if is_exact else STATUS_SIMILAR
                    matched_cands.append((cand_rec, cand_status, score))

            # Single-hop exact-twin attachment inside regular distributor groups
            if matched_cands and not d_rec.is_national:
                twin_cands: List[Tuple[OutletRecord, str, float]] = []
                for mc_rec, _, _ in matched_cands:
                    for key in mc_rec.blocking_keys:
                        if key[1] in ("name", "empty") or key not in dist_index:
                            continue
                        for t_idx in dist_index[key]:
                            if t_idx in visited_dist_indices:
                                continue
                            t_rec = unmatched_distrib[t_idx]
                            if t_rec.is_national:
                                continue
                            t_sc, t_ex = calculate_outlet_match_score(mc_rec, t_rec)
                            if t_ex and t_sc >= NAME_EXACT_THRESHOLD and not _has_hard_conflict(d_rec, t_rec):
                                visited_dist_indices.add(t_idx)
                                twin_cands.append((t_rec, STATUS_SIMILAR, 90.0))
                matched_cands.extend(twin_cands)

            if matched_cands:
                has_ident = any(s == STATUS_IDENTICAL for _, s, _ in matched_cands)
                is_weak_leader = getattr(d_rec, "is_globus_short", False) or _has_no_geography(d_rec)
                main_status = STATUS_IDENTICAL if (has_ident or not is_weak_leader) else STATUS_SIMILAR
                leader_score = 75.0 if main_status == STATUS_SIMILAR else 100.0
                current_group.append((d_rec, main_status, leader_score))
                current_group.extend(matched_cands)
                dist_groups.append(current_group)
            else:
                current_group.append((d_rec, STATUS_UNIQUE, 0.0))
                dist_groups.append(current_group)

        # Step 4: Build final ordered output list
        output_rows: List[Tuple[Any, ...]] = []
        current_final_id = 1

        # 4a: Master groups that have at least one distributor match
        # (Master records with no distributor matches are EXCLUDED per requirements)
        for m_idx, d_matches in master_matches.items():
            m_rec = self.master_records[m_idx]

            # Master outlet status: "Одинаковая" if at least one distributor point matches identically,
            # otherwise "Похожая"
            has_identical = any(status == STATUS_IDENTICAL for _, status, _ in d_matches)
            master_status = STATUS_IDENTICAL if has_identical else STATUS_SIMILAR

            # Master outlet first
            if include_similarity:
                output_rows.append((current_final_id, master_status, m_rec.raw_row, 100.0))
                for d_rec, dist_status, dist_score in d_matches:
                    output_rows.append((current_final_id, dist_status, d_rec.raw_row, dist_score))
            else:
                output_rows.append((current_final_id, master_status, m_rec.raw_row))
                for d_rec, dist_status, _ in d_matches:
                    output_rows.append((current_final_id, dist_status, d_rec.raw_row))

            current_final_id += 1

        # 4b: Distributor-only groups (both multi-record and unique)
        for d_group in dist_groups:
            for item in d_group:
                d_rec = item[0]
                dist_status = item[1]
                dist_score = item[2]
                if include_similarity:
                    output_rows.append((current_final_id, dist_status, d_rec.raw_row, dist_score))
                else:
                    output_rows.append((current_final_id, dist_status, d_rec.raw_row))
            current_final_id += 1

        return output_rows
