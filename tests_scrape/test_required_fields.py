"""The figures an ESC, a frame and a motor need before promote passes them (REQUIRED_FIELDS), read from the makers' saved pages through
their adapters as the pipeline runs them (CLAUDE.md section 2, rules 3 and 5): each figure from the page's own statement, with the
statement as its provenance where a rule reads it, and none where the page leaves it out, so the part stays held with that reason.
The pages are verbatim excerpts of the captures tests_scrape/fixtures/README.md names."""
from __future__ import annotations

import hashlib
from datetime import date

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.normalise import canonical_key, derive_fields, esc_channel_counts
from rotorforge_engine.catalog.ingest.promote import gate
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.cnhl import CNHL, resold_maker
from rotorforge_scrape.adapters.manufacturers.happymodel import HAPPYMODEL
from rotorforge_scrape.adapters.manufacturers.iflight import IFLIGHT
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.adapters.manufacturers.lumenier import LUMENIER
from rotorforge_scrape.adapters.manufacturers.speedybee import SPEEDYBEE
from rotorforge_scrape.adapters.manufacturers.tbs import TBS
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR

from .fakes import fixture_bytes, fixture_text

TM_ALPHA = "https://store.tmotor.com/product/alpha-40a-6s-esc.html"
IF_BORG60 = "https://shop.iflight.com/Borg-60-ESC-Pro3803"
KDE_UAS35 = "https://www.kdedirect.com/products/kde-uas35hvc"
SB_60A = "https://www.speedybee.com/speedybee-bls-60a-30x30-4-in-1-esc/"
LUM_100A = "https://www.lumenier.com/products/lumenier-elite-pro-100a-v2-1-6-12s-4-in-1-am32-esc-30x30"
TBS_LUCID = "https://www.team-blacksheep.com/products/prod:lucid_4in1"
HM_BS415 = "https://www.happymodel.cn/index.php/2018/07/31/bs415-blheli_s-15a-20x20mm-four-in-one-tune-2-4s/"
HM_EX1105 = "https://www.happymodel.cn/index.php/2019/10/11/happymodel-ex1105-kv5200-brushless-motors/"
HM_EX1103 = "https://www.happymodel.cn/index.php/2022/09/05/bassline-spare-part-ex1103-kv11000-brushless-motor/"
IF_AOS5 = "https://shop.iflight.com/AOS5-V5-Pro3735"
IF_F5V3 = "https://shop.iflight.com/Nazgul-Evoque-F5-V3-Frame-Kit-Pro2407"
CNHL_FLYFUN = "https://chinahobbyline.com/products/hobbywing-flyfun-110a-hv-opto-v5-esc"
CNHL_6S = "https://chinahobbyline.com/products/cnhl-speedy-pizza-2200mah-6s-120c-lipo-battery"
CNHL_6S_TITLE = "CNHL Speedy Pizza Series 2200mAh 22.2V 6S 120C LiPo Battery with XT60 Plug"  # the products.json title discovery files


def read(adapter: SourceAdapter, host: str, name: str, url: str, category: str, mpn: str, title: str | None = None) -> list[CandidateRecord]:
    """The records the adapter's parser gives for a saved page, as the spec refresh and the reparse call it."""
    page = fixture_bytes(host, name)
    cap = RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html", sha256=hashlib.sha256(page).hexdigest(), path=f"/tmp/{name}")
    many = getattr(adapter, "parse_many", None)
    return many(cap, page, category, mpn, title) if many is not None else [adapter.parse_specs(cap, page, category, mpn, title)]


def held_for(rec: CandidateRecord) -> list[str]:
    """The reasons promote's gate holds the record for; [] when it promotes it."""
    assert rec.source is not None
    return gate(rec.to_component_dict(), {rec.source.id: rec.source.publisher_class})[1]


def test_an_escs_current_keys_read_as_its_maker_prints_them():
    """T-Motor's 'Con. Current' (ALPHA 40A 6S), iFlight's 'Max. Continuous Current' and 'Max. Burst Current' (Borg 60) and KDE's 'Maximum
    Continuous Current*' and 'Maximum Peak Current' (UAS35HVC) are the ESC's continuous and burst currents: the first four were not read,
    and KDE's continuous key was read as a motor's maximum, a field no ESC has. KDE's 'ESC Weight: 54 g (84 g with Wires/Bullets)' is the
    weight as delivered, 84 g (DECISIONS.md section 6). iFlight's page prints no channel count and no line one follows from, so it is
    held as missing that one field, never on an assumed one; on a motor the continuous key stays its rated maximum."""
    assert "<td>Con. Current</td><td>20A</td>" in fixture_text("store.tmotor.com", "product_alpha-40a-6s-esc_excerpt.html")
    alpha = read(TMOTOR, "store.tmotor.com", "product_alpha-40a-6s-esc_excerpt.html", TM_ALPHA, "esc", "ALPHA 40A 6S", "T-Motor ALPHA 40A 6S")[0]
    assert (alpha.fields["cont_current_a"], alpha.fields["burst_current_a"]) == (20.0, 40.0)  # 'Peak Current(10s): 40A'
    assert "<p>Max. Continuous Current: 60A</p>" in fixture_text("shop.iflight.com", "product_borg-60-esc_excerpt.html")
    borg = read(IFLIGHT, "shop.iflight.com", "product_borg-60-esc_excerpt.html", IF_BORG60, "esc", "202020022489", "Borg 60 ESC")[0]
    assert (borg.fields["cont_current_a"], borg.fields["burst_current_a"]) == (60.0, 65.0)  # 'Max. Burst Current: 65A (10s)'
    kde = read(KDE, "kdedirect.com", "product_kde-uas35hvc_excerpt.html", KDE_UAS35, "esc", "KDE-UAS35HVC")[0]
    assert (kde.fields["cont_current_a"], kde.fields["burst_current_a"], kde.fields["mass_g"]) == (35.0, 60.0, 84.0)  # '35 A (180 s)', '60 A (5 s)'
    assert "max_current_a" not in kde.fields and "84 g with Wires/Bullets" in kde.field_note["mass_g"]
    assert "channels" not in borg.fields and is_held(borg) is None and held_for(borg) == ["missing required field 'channels'"]
    # T-Motor's ALPHA page prints its three motor cables and KDE's its one three-wire control lead, so each one channel is computed and
    # the part passes the gate (CAT-070, CAT-071)
    assert alpha.fields["channels"] == 1 and is_held(alpha) is None and held_for(alpha) == []
    assert kde.fields["channels"] == 1 and is_held(kde) is None and held_for(kde) == []
    assert kde.field_note["channels"] == ("channels 1: the page's 'ESC Control Lead: 22 AWG, 3-Wire JR (W-R-B)' prints one control lead of three wires, "
                                          "which takes one throttle signal for one motor")
    assert canonical_key("Maximum Continuous Current*", "motor") == "max_current_a" and canonical_key("Con. Current", "motor") is None


def test_an_escs_channel_count_is_the_count_its_current_lines_print():
    """A 4-in-1 board's current lines print the count beside the per-channel figure: SpeedyBee's 'Continuous Current: 60A * 4',
    Lumenier's '100A x4 ch' on both its lines, TBS's 'Rated current: 60A x 4, 300 seconds' beside 'Peak Current: 70A x 4, 60 seconds',
    Happymodel's 'Con. Current: 15A*4'. Each record files 4 channels, stated, its provenance note quoting the lines, and promotes, but
    TBS's, whose page prints no weight: an ESC states its mass to be sourced (ENG-146), so it is held for it. A page
    that prints no count (the Borg 60's 'Max. Continuous Current: 60A') states none, whatever its name says; lines that print different
    counts state none either (synthetic forms, no saved page prints them)."""
    sb = read(SPEEDYBEE, "speedybee.com", "product_speedybee-bls-60a-30x30-4-in-1-esc_excerpt.html", SB_60A, "esc", "BLS-60A-30X30-4-IN-1-ESC")[0]
    lum = read(LUMENIER, "lumenier.com", "product_lumenier-elite-pro-100a-v2-1-6-12s-4-in-1-am32-esc-30x30_excerpt.html", LUM_100A, "esc", "22873")[0]
    tbs = read(TBS, "team-blacksheep.com", "product_lucid_4in1_excerpt.html", TBS_LUCID, "esc", "LUCID 6S 4IN1 ESC", "TBS Lucid 6S 4in1 ESC")[0]
    bs415 = read(HAPPYMODEL, "happymodel.cn", "product_bs415_excerpt.html", HM_BS415, "esc", "BS415", "BS415 BLHELI_S 15A 20x20mm four in one tune 2-4s")[0]
    for rec, lines, amps in ((sb, "'Continuous Current: 60A * 4'", 60.0),
                             (lum, "'Continuous Current: 100A x4 ch' and 'Peak Current: 120A x4 ch'", 100.0),
                             (tbs, "'Rated current: 60A x 4, 300 seconds' and 'Peak Current: 70A x 4, 60 seconds'", 60.0),
                             (bs415, "'Con. Current: 15A*4'", 15.0)):
        note = f"channels 4 as printed in {lines}, the count beside the per-channel current"
        prov = rec.to_component_dict()["provenance"]["channels"]
        assert (rec.fields["channels"], rec.fields["cont_current_a"]) == (4, amps), rec.mpn
        assert (prov["derivation"], prov["note"]) == ("stated", note) and note in rec.notes
        assert is_held(rec) is None and held_for(rec) == ([] if rec is not tbs else ["missing required field 'mass_g'"]), rec.mpn
    borg = read(IFLIGHT, "shop.iflight.com", "product_borg-60-esc_excerpt.html", IF_BORG60, "esc", "202020022489", "Borg 60 ESC")[0]
    assert "channels" not in borg.fields
    d = derive_fields("esc", {}, {}, None, {"Continuous Current": "60A x 4", "Peak Current": "80A x 2"})
    assert d.fields == {} and d.left_out == {"channels": "channels left out: the current lines print different counts (2, 4): "
                                                         "'Continuous Current: 60A x 4' and 'Peak Current: 80A x 2'"}
    assert esc_channel_counts("Continuous Current", "4x 60A") == [4] and esc_channel_counts("Motor Output Wires", "3 × 18AWG × 100mm") == []
    assert esc_channel_counts("Continuous Current", "55A (per channel) / 220A (4-in-1)") == []  # a product word counts nothing


def test_a_frames_wheelbase_reads_one_figure_and_none_for_two_configurations():
    """iFlight's 'Frame wheelbase' key is the wheelbase (it was not read): the AOS 5 V5.1's '228mm'. The Nazgul Evoque F5 V3 prints one
    per configuration, '236mm (DeadCat-default) / 239mm (True X-switchable)': two figures, no one wheelbase, the line raw (the reader took
    the first figure of such a line before). Neither page prints an arm count or a largest propeller, so both frames stay held for them."""
    aos = read(IFLIGHT, "shop.iflight.com", "product_aos-5-v5.1-frame-kit_excerpt.html", IF_AOS5, "frame", "103010015474", "AOS 5 V5.1 Frame Kit")[0]
    assert (aos.fields["wheelbase_mm"], aos.fields["mass_g"]) == (228.0, 165.0)
    assert held_for(aos) == ["parse error: Frame: arms: Field required; max_prop_in: Field required"]
    f5 = read(IFLIGHT, "shop.iflight.com", "product_nazgul-evoque-f5-v3-frame-kit_excerpt.html", IF_F5V3, "frame", "103010018791*1", "Nazgul Evoque F5 V3 Frame Kit")[0]
    assert "wheelbase_mm" not in f5.fields and f5.unmapped["Frame wheelbase"] == "236mm (DeadCat-default) / 239mm (True X-switchable)"
    assert held_for(f5) == ["parse error: Frame: arms: Field required; wheelbase_mm: Field required; max_prop_in: Field required"]


def test_a_happymodel_motors_kv_and_cells_come_from_its_model_line():
    """Happymodel's motor posts print the KV only in the model line: 'Item Name: 1105 KV5200 3-4S Brushless Motor' (EX1105 KV5200, which
    prints its cells there too) and 'Mode: EX1103 KV11000'. Each KV is read where it is the one KV the title names, the line quoted in the
    field's note, and both motors promote; the same EX1105 page under a title naming another KV gives no KV."""
    ex1105 = read(HAPPYMODEL, "happymodel.cn", "product_ex1105-kv5200_excerpt.html", HM_EX1105, "motor", "EX1105 5200KV", "Happymodel EX1105 KV5200 Brushless motors")[0]
    assert {k: ex1105.fields[k] for k in ("kv", "cells_min", "cells_max", "mass_g")} == {"kv": 5200.0, "cells_min": 3, "cells_max": 4, "mass_g": 5.7}
    assert ex1105.field_note["kv"] == ("kv 5200 as printed in the model line 'Item Name: 1105 KV5200 3-4S Brushless Motor', the one KV the title "
                                       "'Happymodel EX1105 KV5200 Brushless motors' names")
    assert ex1105.field_note["cells_min"] == "cells 3 to 4 as printed in the model line 'Item Name: 1105 KV5200 3-4S Brushless Motor'; the post prints no cells line"
    assert is_held(ex1105) is None and held_for(ex1105) == []
    ex1103 = read(HAPPYMODEL, "happymodel.cn", "product_ex1103-kv11000_excerpt.html", HM_EX1103, "motor", "EX1103 11000KV",
                  "Happymodel EX1103 KV11000 brushless motor for Mobula8/Bassline")[0]
    assert ex1103.fields["kv"] == 11000.0 and "'Mode: EX1103 KV11000'" in ex1103.field_note["kv"] and held_for(ex1103) == []
    other = read(HAPPYMODEL, "happymodel.cn", "product_ex1105-kv5200_excerpt.html", HM_EX1105, "motor", "EX1105 6000KV", "Happymodel EX1105 KV6000 Brushless motors")[0]
    assert "kv" not in other.fields  # the engine's KV from the name is withdrawn: the page's model line names another
    assert ("kv left out: the name 'Happymodel EX1105 KV6000 Brushless motors' names KV 6000 and the model line 'Item Name: 1105 KV5200 3-4S "
            "Brushless Motor' names KV 5200; which motor the record is, the page does not tell") in other.notes


def test_a_cnhl_page_of_another_makers_part_is_held_as_a_reseller_copy():
    """CNHL's store sells Hobbywing's ESCs: the FlyFun 110A page prints 'Brand: Hobbywing' and its title opens with the maker. The record
    would file Hobbywing's part under CNHL's name from a reseller's copy, so it is held with the reason; CNHL's own pack is not."""
    flyfun = read(CNHL, "chinahobbyline.com", "product_hobbywing-flyfun-110a-hv-opto-v5-esc_excerpt.html", CNHL_FLYFUN, "esc", "30201701")[0]
    assert is_held(flyfun) == ("the page's maker line 'Brand: Hobbywing' names another maker than CNHL: CNHL's store resells it, and a reseller "
                               "page is no source (DECISIONS.md section 6); the maker's own documentation is")
    pizza = read(CNHL, "chinahobbyline.com", "product_speedy-pizza-2200mah-6s_excerpt.html", CNHL_6S, "battery", "2201206PZ", CNHL_6S_TITLE)[0]
    assert is_held(pizza) is None and held_for(pizza) == []
    title = "Hobbywing EZRUN MAX10 G2S 140A 2-4S Sensored Brushless ESC with Bluetooth"
    assert resold_maker(title, {}) == f"the title '{title}' names Hobbywing as the part's maker"
    assert resold_maker("CNHL Horten Ho 229 Battery Hatch", {"Brand": "CNHL / AviNationRC"}) is None  # CNHL beside its partner
