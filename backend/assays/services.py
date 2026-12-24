import re
from decimal import Decimal
from pathlib import Path
from django.conf import settings
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side


# Реальный список амплификаторов лаборатории (из бланка ВНИИР им. Н.И. Вавилова)
VNIIR_THERMOCYCLERS = [
    ("Eppendorf", "EPP-OLD", "ПЦР-комната", "cols_1_12", "Eppendorf Mastercycler (градиент по колонкам 1 → 12)"),
    ("Eppendorf new", "EPP-NEW", "ПЦР-комната", "cols_1_12", "Eppendorf Mastercycler new (градиент по колонкам 1 → 12)"),
    ("Eppendorf new left", "EPP-NEW-L", "ПЦР-комната", "cols_1_12", "Eppendorf Mastercycler new left (градиент по колонкам 1 → 12)"),
    ("Perkin Elmer", "PE-1", "ПЦР-комната", "none", "Perkin Elmer амплификатор"),
    ("C1000-1", "C1000-1", "ПЦР-комната", "rows_a_h", "Bio-Rad C1000 Touch #1 (градиент по рядам A → H)"),
    ("C1000-2", "C1000-2", "ПЦР-комната", "rows_a_h", "Bio-Rad C1000 Touch #2 (градиент по рядам A → H)"),
    ("Тетрада", "TETRAD-1", "ПЦР-комната", "rows_a_h", "Bio-Rad DNA Engine Tetrad"),
]

# Справочник из 8 рабочих протоколов ВНИИР им. Н.И. Вавилова
VNIIR_PROTOCOL_PRESETS = [
    {
        "key": "vrn_a1c_red",
        "title": "Vrn-A1c (NAR356) / Шаблон для Алисы",
        "buffer_hint": "5x-буфер RED Евроген",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 4.0,
        "buffer_stock": 5.0,
        "buffer_final": 1.0,
        "mg_stock": 50.0,
        "mg_final": 1.5,
        "dntp_stock": 10.0,
        "dntp_final": 0.4,
        "primers_count": 2,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
    {
        "key": "ex1cf_grade",
        "title": "Ex1CF_Intr1BR3-Grade",
        "buffer_hint": "10x Метабион (free-MgCl2)",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 4.0,
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 50.0,
        "mg_final": 2.5,
        "dntp_stock": 10.0,
        "dntp_final": 0.3,
        "primers_count": 2,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
    {
        "key": "ex1cf_mas30120_61",
        "title": "Ex1CF_Intr1BR3-MAS30120_61 (Nar3456)",
        "buffer_hint": "10x Метабион (с MgCl2 2.5)",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 4.0,
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 50.0,
        "mg_final": 0.0,
        "dntp_stock": 10.0,
        "dntp_final": 0.4,
        "primers_count": 2,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
    {
        "key": "intr1d_r3_r4_3p",
        "title": "Intr1D-R3-R4 (3 праймера, с MgCl2 в буфере)",
        "buffer_hint": "10x Метабион (с MgCl2 2.5)",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 4.0,
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 50.0,
        "mg_final": 0.0,
        "dntp_stock": 10.0,
        "dntp_final": 0.4,
        "primers_count": 3,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
    {
        "key": "vrn_b_3p_free",
        "title": "Vrn-B (3 праймера, буфер free)",
        "buffer_hint": "10x Синтол (free-MgCl2)",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 4.0,
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 50.0,
        "mg_final": 2.5,
        "dntp_stock": 10.0,
        "dntp_final": 0.4,
        "primers_count": 3,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
    {
        "key": "vrn_a1c_nc",
        "title": "Vrn-A1c-НЦ-20.08.25",
        "buffer_hint": "10x-буфер Синтол",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 4.0,
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 25.0,
        "mg_final": 1.5,
        "dntp_stock": 10.0,
        "dntp_final": 0.4,
        "primers_count": 2,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
    {
        "key": "nargr_luna_nc",
        "title": "NARГР / VRNAF_VRNINTRF_НЦ (LuNA)",
        "buffer_hint": "10x-буфер Синтол",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 2.0,
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 25.0,
        "mg_final": 2.5,
        "dntp_stock": 2.5,
        "dntp_final": 0.3,
        "primers_count": 2,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
    {
        "key": "luf234_biolabmix",
        "title": "luf234 (SCOT EX 56 / 51)",
        "buffer_hint": "10x-буфер Биолабмикс",
        "reaction_volume_ul": 20.0,
        "dna_volume_ul": 4.0,
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 50.0,
        "mg_final": 2.5,
        "dntp_stock": 10.0,
        "dntp_final": 0.4,
        "primers_count": 2,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    },
]


def build_default_vniir_components(preset: dict | None = None) -> list:
    p = preset or {
        "buffer_hint": "10x Метабион / Синтол (5x Евроген)",
        "buffer_stock": 10.0,
        "buffer_final": 1.0,
        "mg_stock": 50.0,
        "mg_final": 2.5,
        "dntp_stock": 10.0,
        "dntp_final": 0.4,
        "primers_count": 2,
        "taq_stock": 5.0,
        "taq_final": 0.75,
    }
    p3_final = 0.5 if p.get("primers_count", 2) >= 3 else 0.0
    return [
        {"name": "ПЦР-буфер (10x или 5x)", "reagent_hint": p["buffer_hint"], "unit_mode": "x", "stock_conc": p["buffer_stock"], "final_conc": p["buffer_final"]},
        {"name": "Хлорид магния (MgCl2)", "reagent_hint": "MgCl2 50 или 25 mM (0 = в буфере)", "unit_mode": "mM", "stock_conc": p["mg_stock"], "final_conc": p["mg_final"]},
        {"name": "Смесь dNTPs", "reagent_hint": "dNTPs Евроген (10 mM или 2.5 mM)", "unit_mode": "mM", "stock_conc": p["dntp_stock"], "final_conc": p["dntp_final"]},
        {"name": "Праймер F (прямой)", "reagent_hint": "рабочий сток 100 или 10 µM", "unit_mode": "uM", "stock_conc": 100.0, "final_conc": 0.5},
        {"name": "Праймер R1 (обратный 1)", "reagent_hint": "сток 100 или 10 µM", "unit_mode": "uM", "stock_conc": 100.0, "final_conc": 0.5},
        {"name": "Праймер R2 (3-й праймер)", "reagent_hint": "0 = для 2 праймеров", "unit_mode": "uM", "stock_conc": 100.0, "final_conc": p3_final},
        {"name": "Праймер 4 (доп. мультиплекс)", "reagent_hint": "Опционально (0 = не используется)", "unit_mode": "uM", "stock_conc": 100.0, "final_conc": 0.0},
        {"name": "Taq-полимераза", "reagent_hint": "Taq Диалат / Синтол (5 U/µL)", "unit_mode": "U", "stock_conc": p["taq_stock"], "final_conc": p["taq_final"]},
        {"name": "Вода (H2O)", "reagent_hint": "H2O (milli-Q / деионизованная)", "unit_mode": "water", "stock_conc": 0.0, "final_conc": 0.0},
    ]


def calculate_vniir_master_mix(
    components: list,
    total_rxn: float,
    reaction_volume_ul: float = 20.0,
    dna_volume_ul: float = 4.0,
    split_tubes: int = 2,
) -> dict:
    """
    Точный расчёт по формулам ВНИИР им. Н.И. Вавилова:
    - Буфер (x), MgCl2 (mM), dNTPs (mM), Праймеры (µM): vol_1_rxn = (Final * V_rxn) / Stock
    - Taq-полимераза (U/µL → U/rxn): vol_1_rxn = Final / Stock
    - Вода (H2O): vol_1_rxn = (V_rxn - V_dna) - SUM(остальных компонентов)
    - Общий MM = vol_1_rxn * total_rxn
    - На 1 пробирку = Общий MM / split_tubes
    """
    v_rxn = float(reaction_volume_ul)
    v_dna = float(dna_volume_ul)
    v_mm = round(v_rxn - v_dna, 4)
    n_rxn = float(total_rxn)
    tubes = max(int(split_tubes or 1), 1)

    non_water_sum = 0.0
    computed = []
    water_idx = None

    for idx, comp in enumerate(components):
        mode = comp.get("unit_mode", "fixed")
        stock = float(comp.get("stock_conc") or 0)
        final = float(comp.get("final_conc") or 0)

        if mode == "water":
            water_idx = idx
            vol_1 = 0.0
        elif mode in ("x", "mM", "uM"):
            vol_1 = (final * v_rxn) / stock if stock > 0 else 0.0
            non_water_sum += vol_1
        elif mode == "U":
            vol_1 = final / stock if stock > 0 else 0.0
            non_water_sum += vol_1
        else:
            vol_1 = float(comp.get("volume_per_rxn_ul") or 0)
            non_water_sum += vol_1

        computed.append({
            "name": comp.get("name", ""),
            "reagent_hint": comp.get("reagent_hint", ""),
            "unit_mode": mode,
            "stock_conc": stock,
            "final_conc": final,
            "volume_per_rxn_ul": round(vol_1, 4),
        })

    water_vol = round(v_mm - non_water_sum, 4)
    if water_idx is not None:
        computed[water_idx]["volume_per_rxn_ul"] = water_vol

    balance_ok = water_vol >= 0
    total_mm_sum = 0.0
    per_tube_sum = 0.0
    for row in computed:
        tot = round(row["volume_per_rxn_ul"] * n_rxn, 2)
        per_tube = round(tot / tubes, 2)
        row["total_volume_ul"] = tot
        row["per_tube_volume_ul"] = per_tube
        total_mm_sum += tot
        per_tube_sum += per_tube

    return {
        "reaction_volume_ul": v_rxn,
        "dna_volume_ul": v_dna,
        "mastermix_per_rxn_ul": v_mm,
        "total_rxn": n_rxn,
        "split_tubes": tubes,
        "water_volume_per_rxn_ul": water_vol,
        "balance_ok": balance_ok,
        "balance_status": "Норма (OK)" if balance_ok else "ОШИБКА! Объём компонентов превышает Mastermix",
        "total_mix_ul": round(total_mm_sum, 2),
        "per_tube_mix_ul": round(per_tube_sum, 2),
        "rows": computed,
    }


def _clean_dna(seq: str) -> str:
    return re.sub(r"[^ATGCRYSWKMBDHVN]", "", (seq or "").upper())


def calculate_primer_stats(seq: str, polymerase: str = "taq") -> dict:
    clean = _clean_dna(seq)
    if not clean:
        return {"sequence": "", "length": 0, "gc_percent": 0.0, "tm_c": None}
    length = len(clean)
    a = clean.count("A")
    t = clean.count("T")
    g = clean.count("G")
    c = clean.count("C")
    gc_percent = round(((g + c) / length) * 100.0, 1)

    if length < 14:
        tm = 2.0 * (a + t) + 4.0 * (g + c)
    else:
        tm = 64.9 + 41.0 * (g + c - 16.4) / length

    if polymerase == "q5":
        tm += 3.0
    elif polymerase == "phusion":
        tm += 2.5

    return {
        "sequence": clean,
        "length": length,
        "gc_percent": gc_percent,
        "tm_c": round(tm, 1),
    }


def calculate_annealing_pair(forward_seq: str, reverse_seq: str, polymerase: str = "taq") -> dict:
    f_stats = calculate_primer_stats(forward_seq, polymerase)
    r_stats = calculate_primer_stats(reverse_seq, polymerase)
    warnings = []
    recommended_ta = None
    delta_tm = None

    if f_stats["tm_c"] is not None and r_stats["tm_c"] is not None:
        lower_tm = min(f_stats["tm_c"], r_stats["tm_c"])
        delta_tm = round(abs(f_stats["tm_c"] - r_stats["tm_c"]), 1)
        if delta_tm > 4.0:
            warnings.append(f"Большая разница Tm между праймерами ({delta_tm} °C > 4 °C): возможна неспецифика или слабый выход.")
        if polymerase == "q5":
            recommended_ta = round(min(lower_tm + 1.0, 72.0), 1)
        elif polymerase == "phusion":
            recommended_ta = round(min(lower_tm + 2.0, 72.0), 1)
        else:
            recommended_ta = round(lower_tm - 4.0, 1)
    elif f_stats["tm_c"] is not None:
        recommended_ta = round(f_stats["tm_c"] - 4.0, 1)

    for label, st in (("Forward", f_stats), ("Reverse", r_stats)):
        if st["length"] and (st["gc_percent"] < 40 or st["gc_percent"] > 65):
            warnings.append(f"{label}: GC-состав {st['gc_percent']}% (оптимум 40–65%).")

    suggested_grad_min = round(recommended_ta - 5.0, 1) if recommended_ta else 52.0
    suggested_grad_max = round(recommended_ta + 5.0, 1) if recommended_ta else 64.0

    return {
        "polymerase": polymerase,
        "forward": f_stats,
        "reverse": r_stats,
        "delta_tm": delta_tm,
        "recommended_ta_c": recommended_ta,
        "suggested_gradient": {"min_c": suggested_grad_min, "max_c": suggested_grad_max},
        "warnings": warnings,
    }


def calculate_gradient_layout(min_temp: float, max_temp: float, cycler_type: str = "c1000") -> dict:
    t_min = float(min_temp)
    t_max = float(max_temp)
    if t_max < t_min:
        t_min, t_max = t_max, t_min
    span = t_max - t_min

    if cycler_type == "eppendorf":
        fractions = [0.0, 0.04, 0.11, 0.21, 0.33, 0.46, 0.59, 0.72, 0.83, 0.91, 0.97, 1.0]
        zones = [
            {"zone": f"Колонка {idx + 1}", "temp_c": round(t_min + span * frac, 1)}
            for idx, frac in enumerate(fractions)
        ]
        return {
            "cycler_type": "eppendorf",
            "cycler_name": "Eppendorf / Eppendorf new / new left (градиент по колонкам 1 → 12)",
            "orientation": "columns",
            "min_c": round(t_min, 1),
            "max_c": round(t_max, 1),
            "zones": zones,
            "note": f"Установите центр градиента {round((t_min + t_max) / 2, 1)} °C и размах ±{round(span / 2, 1)} °C.",
        }

    rows = ["A", "B", "C", "D", "E", "F", "G", "H"]
    fractions_from_top = [1.0, 0.92, 0.79, 0.61, 0.39, 0.21, 0.08, 0.0]
    zones = [
        {"zone": f"Ряд {row}", "temp_c": round(t_min + span * frac, 1)}
        for row, frac in zip(rows, fractions_from_top)
    ]
    return {
        "cycler_type": "c1000",
        "cycler_name": "Bio-Rad C1000-1 / C1000-2 (градиент по рядам A → H)",
        "orientation": "rows",
        "min_c": round(t_min, 1),
        "max_c": round(t_max, 1),
        "zones": zones,
        "note": f"Ряд A = {round(t_max, 1)} °C (максимум), Ряд H = {round(t_min, 1)} °C (минимум).",
    }


def calculate_master_mix(components: list, samples_count: int, controls_count: int = 2, extra_percent: float = 10.0) -> dict:
    base_n = int(samples_count) + int(controls_count)
    n_eff = round(base_n * (1.0 + float(extra_percent) / 100.0), 2)
    rows = []
    per_rxn_sum = 0.0
    total_sum = 0.0
    for item in components:
        per_rxn = float(item.get("volume_per_rxn_ul") or 0)
        tot = round(per_rxn * n_eff, 2)
        per_rxn_sum += per_rxn
        total_sum += tot
        rows.append({
            "name": item.get("name", ""),
            "volume_per_rxn_ul": round(per_rxn, 3),
            "total_volume_ul": tot,
        })
    return {
        "base_reactions": base_n,
        "effective_reactions": n_eff,
        "extra_percent": float(extra_percent),
        "per_rxn_mix_ul": round(per_rxn_sum, 2),
        "total_mix_ul": round(total_sum, 2),
        "rows": rows,
    }


def export_assay_to_author_folder(assay) -> str:
    """
    Сохраняет электронный дубль бумажного бланка ВНИИР им. Н.И. Вавилова (XLSX с живыми формулами)
    в личную папку автора: media/lab_journals/<username>/<YYYY>/<MM>/<YYYY-MM-DD>_<TYPE>_<id>_<title>.xlsx
    """
    media_root = Path(getattr(settings, "MEDIA_ROOT", settings.BASE_DIR / "media"))
    username = re.sub(r"[^a-zA-Z0-9_.-]", "_", assay.actor.username if assay.actor_id else "unknown")
    day = assay.actual_day
    target_dir = media_root / "lab_journals" / username / f"{day.year:04d}" / f"{day.month:02d}"
    target_dir.mkdir(parents=True, exist_ok=True)

    safe_title = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ_-]+", "_", assay.title).strip("_")[:40] or "assay"
    filename = f"{day.isoformat()}_{assay.assay_type.upper()}_{assay.pk}_{safe_title}.xlsx"
    full_path = target_dir / filename

    wb = Workbook()
    ws = wb.active
    ws.title = "Бланк ВНИИР"

    title_fill = PatternFill("solid", fgColor="1E3A5F")
    header_fill = PatternFill("solid", fgColor="334155")
    input_fill = PatternFill("solid", fgColor="E0F2FE")
    auto_fill = PatternFill("solid", fgColor="ECFDF5")
    white_bold = Font(bold=True, color="FFFFFF")
    bold_font = Font(bold=True)
    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws.merge_cells("A1:H1")
    ws["A1"] = f"ВНИИР им. Н.И. Вавилова — {assay.get_assay_type_display()}: {assay.title}"
    ws["A1"].font = Font(bold=True, color="FFFFFF", size=12)
    ws["A1"].fill = title_fill
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

    # 1. Блоки образцов (A4:D13) и 2. Параметры реакции (E4:H13)
    ws["A4"] = "1. БЛОКИ ОБРАЗЦОВ И КОЛИЧЕСТВО РЕАКЦИЙ"
    ws["A4"].font = bold_font
    ws["E4"] = "2. ПАРАМЕТРЫ ОДНОЙ РЕАКЦИИ И ПРОТОКОЛА"
    ws["E4"].font = bold_font

    headers_top = [("A5", "Блок"), ("B5", "Планшет / выборка"), ("C5", "Ряды / стрипы"), ("D5", "Реакций (rxn)"),
                   ("E5", "Параметр реакции"), ("G5", "Значение"), ("H5", "Ед. изм.")]
    for cell_ref, text in headers_top:
        ws[cell_ref] = text
        ws[cell_ref].fill = header_fill
        ws[cell_ref].font = white_bold

    blocks = list(assay.blocks_json or [])
    if not blocks:
        blocks = [{"plate": assay.title, "strips": "1--12", "rxn": assay.samples_count}]
    for i in range(6):
        row = 6 + i
        b = blocks[i] if i < len(blocks) else {"plate": "", "strips": "", "rxn": 0}
        ws[f"A{row}"] = f"Блок {i + 1}"
        ws[f"B{row}"] = b.get("plate", "")
        ws[f"C{row}"] = b.get("strips", "")
        ws[f"D{row}"] = int(b.get("rxn") or 0)
        ws[f"D{row}"].fill = input_fill

    ws["A12"] = "Дополнительно"
    ws["B12"] = "Запас на пипетирование"
    ws["D12"] = int(assay.extra_rxn or 0)
    ws["D12"].fill = input_fill
    ws["A13"] = "ВСЕГО РЕАКЦИЙ (Total rxn) [Auto]"
    ws["A13"].font = bold_font
    ws["D13"] = "=SUM(D6:D12)"
    ws["D13"].font = bold_font
    ws["D13"].fill = auto_fill

    params_rows = [
        (6, "Конечный объем 1 реакции", float(assay.reaction_volume_ul), "µL"),
        (7, "Объем ДНК-матрицы на 1 rxn", float(assay.dna_volume_ul), "µL"),
        (8, "Объем Mastermix на 1 rxn [Auto]", "=G6-G7", "µL (без ДНК)"),
        (9, "Исх. концентрация ДНК", float(assay.dna_conc_ng_ul), "ng/µL"),
        (10, "Делить Mastermix на пробирки", int(assay.split_tubes or 1), "проб. / частей"),
        (11, "Дата постановки", assay.actual_day.strftime("%d.%m.%Y"), "дата"),
        (12, "Исполнитель (Carried Out By)", assay.actor.get_full_name() or assay.actor.username, "ФИО"),
    ]
    for r, label, val, unit in params_rows:
        ws[f"E{r}"] = label
        ws[f"G{r}"] = val
        ws[f"H{r}"] = unit
        ws[f"G{r}"].fill = auto_fill if str(val).startswith("=") else input_fill

    # 3. Таблица Mastermix с живыми Excel-формулами
    ws["A15"] = "3. РАСЧЕТ СОСТАВА ПЦР-СМЕСИ (MASTERMIX)"
    ws["A15"].font = bold_font
    mm_headers = ["Компонент ПЦР-смеси", "Марка / реагент", "Stock", "Final", "Ед. изм.", "На 1 rxn (µL)", "Общий MM (µL)", "На 1 пробирку (µL)"]
    for col_idx, text in enumerate(mm_headers, 1):
        c = ws.cell(16, col_idx, text)
        c.fill = header_fill
        c.font = white_bold
        c.alignment = Alignment(horizontal="center")

    comps = list(assay.components.order_by("position", "pk"))
    start_row = 17
    water_row = None
    non_water_rows = []
    for idx, comp in enumerate(comps):
        r = start_row + idx
        ws.cell(r, 1, comp.name)
        ws.cell(r, 2, comp.reagent_hint or "")
        ws.cell(r, 3, float(comp.stock_conc))
        ws.cell(r, 4, float(comp.final_conc))
        ws.cell(r, 5, comp.get_unit_mode_display())

        if comp.unit_mode == "water":
            water_row = r
        else:
            non_water_rows.append(r)
            if comp.unit_mode in ("x", "mM", "uM"):
                ws.cell(r, 6, f"=IF(C{r}>0,(D{r}*$G$6)/C{r},0)")
            elif comp.unit_mode == "U":
                ws.cell(r, 6, f"=IF(C{r}>0,D{r}/C{r},0)")
            else:
                ws.cell(r, 6, float(comp.volume_per_rxn_ul))

        ws.cell(r, 7, f"=F{r}*$D$13")
        ws.cell(r, 8, f"=IF($G$10>0,G{r}/$G$10,G{r})")
        for col_i in range(1, 9):
            ws.cell(r, col_i).border = border

    if water_row is not None:
        if non_water_rows:
            sum_expr = "+".join(f"F{rr}" for rr in non_water_rows)
            ws.cell(water_row, 6, f"=$G$8-({sum_expr})")
        else:
            ws.cell(water_row, 6, "=$G$8")
        ws["E13"] = "Проверка баланса Mastermix"
        ws["G13"] = f'=IF(F{water_row}>=0,"Норма (OK)","ОШИБКА!")'
        ws["G13"].fill = auto_fill

    end_row = start_row + len(comps) - 1
    total_row = end_row + 1
    ws.cell(total_row, 1, "ИТОГО MASTERMIX (без ДНК) [Auto]").font = bold_font
    if comps:
        ws.cell(total_row, 6, f"=SUM(F{start_row}:F{end_row})").font = bold_font
        ws.cell(total_row, 7, f"=SUM(G{start_row}:G{end_row})").font = bold_font
        ws.cell(total_row, 8, f"=SUM(H{start_row}:H{end_row})").font = bold_font

    # 4. Праймеры, программы и 7 амплификаторов ВНИИР
    sec4 = total_row + 2
    ws[f"A{sec4}"] = "4. ПРАЙМЕРЫ И ПРОГРАММА АМПЛИФИКАЦИИ"
    ws[f"A{sec4}"].font = bold_font
    ws[f"E{sec4}"] = "5. АМПЛИФИКАТОР (ОТМЕТКА ПРИБОРА)"
    ws[f"E{sec4}"].font = bold_font

    primer_lines = [
        ("Праймер 1 (прямой F):", assay.forward_primer_seq or "—"),
        ("Праймер 2 (обратный R1):", assay.reverse_primer_seq or "—"),
        ("Праймер 3 (обратный R2):", assay.primer_3_seq or "—"),
        ("Праймер 4 (доп.):", assay.primer_4_seq or "—"),
        ("Температура отжига (Ta):", f"{assay.annealing_temp_c} °C" if assay.annealing_temp_c else "—"),
        ("Программа амплификации 1:", assay.program_1 or "—"),
        ("Программа амплификации 2:", assay.program_2 or "—"),
    ]
    selected_inst = assay.instrument.name if assay.instrument_id else ""
    cycler_names = [c[0] for c in VNIIR_THERMOCYCLERS]

    for idx in range(max(len(primer_lines), len(cycler_names))):
        r = sec4 + 1 + idx
        if idx < len(primer_lines):
            ws[f"A{r}"] = primer_lines[idx][0]
            ws[f"B{r}"] = primer_lines[idx][1]
        if idx < len(cycler_names):
            cname = cycler_names[idx]
            mark = "[ X ]" if selected_inst and cname.lower() in selected_inst.lower() else "[   ]"
            ws[f"E{r}"] = "Амплификатор:"
            ws[f"F{r}"] = mark
            ws[f"G{r}"] = cname

    rem_row = sec4 + max(len(primer_lines), len(cycler_names)) + 2
    ws[f"A{rem_row}"] = "Примечания (Remarks):"
    ws[f"B{rem_row}"] = assay.program_notes or (
        f"Раскапывание: по {assay.mastermix_per_rxn_ul} µL Mastermix + {assay.dna_volume_ul} µL ДНК "
        f"({assay.dna_conc_ng_ul} ng/µL) = {assay.reaction_volume_ul} µL в лунку."
    )
    sig_row = rem_row + 2
    ws[f"A{sig_row}"] = "Work Carried Out By:"
    ws[f"B{sig_row}"] = assay.actor.get_full_name() or assay.actor.username
    ws[f"E{sig_row}"] = "Подпись исполнителя: _________________"

    for col, width in zip("ABCDEFGH", (28, 30, 14, 14, 24, 15, 16, 18)):
        ws.column_dimensions[col].width = width

    wb.save(full_path)
    rel_path = str(full_path.relative_to(media_root))
    assay.journal_file_path = rel_path
    assay.save(update_fields=["journal_file_path"])
    return rel_path
