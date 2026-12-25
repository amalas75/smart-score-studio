import urllib.request
import urllib.error
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List

import fitz  # PyMuPDF
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from music21 import (
    bar,
    chord,
    clef,
    converter,
    dynamics,
    harmony,
    interval,
    key,
    metadata,
    note,
    pitch,
    repeat,
    spanner,
    stream,
    tempo,
    tie,
)
from music21.musicxml import m21ToXml

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SOLFEGE_KO = ["도", "도#", "레", "레#", "미", "파", "파#", "솔", "솔#", "라", "라#", "시"]


def inject_fixed_line_breaks_xml(xml_str: str, measures_per_line: int = 4, has_anacrusis: bool = False) -> str:
    xml_str = re.sub(r'(<measure[^>]*?)\s+width="[^"]*"', r"\1", xml_str)
    xml_str = re.sub(r'(<note[^>]*?)\s+default-x="[^"]*"', r"\1", xml_str)
    xml_str = re.sub(r"<print\b[^>]*/>", "", xml_str)
    xml_str = re.sub(r"<print\b[^>]*>[\s\S]*?</print>", "", xml_str)
    xml_str = re.sub(r"<movement-title>[\s\S]*?</movement-title>", "", xml_str)
    xml_str = xml_str.replace(">Music21<", "><")

    # 첫 번째 마디의 실제 음표/쉼표 길이를 XML에서 직접 재검증하여 정박 미달이면 무조건 5마디 고정
    if not has_anacrusis:
        m1_match = re.search(r"<measure\b[^>]*>[\s\S]*?</measure>", xml_str)
        div_match = re.search(r"<divisions>(\d+)</divisions>", xml_str)
        beats_match = re.search(r"<beats>(\d+)</beats>", xml_str)
        beat_type_match = re.search(r"<beat-type>(\d+)</beat-type>", xml_str)
        if m1_match and div_match and beats_match and beat_type_match:
            divs = int(div_match.group(1))
            beats = int(beats_match.group(1))
            btype = int(beat_type_match.group(1))
            expected_dur = divs * beats * (4.0 / btype)
            durs = [int(x) for x in re.findall(r"<duration>(\d+)</duration>", m1_match.group(0))]
            # chord 태그가 있는 음표 duration 제외 보정 없이 단순 합계가 expected_dur보다 작거나, 음표가 1~2개뿐인 픽업마디면 True
            if 0 < sum(durs) < expected_dur - 1:
                has_anacrusis = True
    first_break_idx = (measures_per_line + 1) if has_anacrusis else measures_per_line

    def process_part(part_match):
        part_xml = part_match.group(0)
        seq_idx = 0

        def replace_measure(m_match):
            nonlocal seq_idx
            full_tag = m_match.group(0)
            cur = seq_idx
            seq_idx += 1

            if cur >= first_break_idx and ((cur - first_break_idx) % measures_per_line == 0):
                return f'{full_tag}\n      <print new-system="yes"/>'
            return full_tag

        return re.sub(r"<measure\b[^>]*>", replace_measure, part_xml)

    return re.sub(r"<part\b[^>]*>[\s\S]*?</part>", process_part, xml_str)


def score_to_xml_string(s: stream.Score, measures_per_line: int = 4) -> str:
    for sl in list(s.recurse().getElementsByClass("SystemLayout")):
        if sl.activeSite is not None:
            sl.activeSite.remove(sl)

    has_anacrusis = False
    first_part = s.parts[0] if s.parts else s
    measures = list(first_part.recurse().getElementsByClass(stream.Measure))
    first_m = measures[0] if measures else None
    ts = first_part.recurse().getElementsByClass("TimeSignature").first()
    full_bar_ql = float(ts.barDuration.quarterLength) if ts is not None else 4.0

    if first_m is not None:
        visible_ql = sum(
            float(el.quarterLength)
            for el in first_m.notesAndRests
            if not getattr(el.style, "hideObjectOnPrint", False)
        )
        note_ql = sum(
            float(el.quarterLength)
            for el in first_m.notes
            if not getattr(el.style, "hideObjectOnPrint", False)
        )
        is_m0 = (first_m.number == 0) or (getattr(first_m, "paddingLeft", 0) or 0) > 0
        # 1마디의 조건(full_bar_ql)을 충족하지 못한 첫 번째 마디이면 무조건 못갖춘마디 -> 첫 행 5마디
        if is_m0 or (0 < visible_ql < full_bar_ql - 1e-4) or (0 < note_ql < full_bar_ql - 1e-4):
            has_anacrusis = True

    exporter = m21ToXml.GeneralObjectExporter(s)
    out_bytes = exporter.parse()
    xml_str = out_bytes.decode("utf-8")

    xml_str = xml_str.replace('<ending number="2" type="stop"', '<ending number="2" type="discontinue"')
    return inject_fixed_line_breaks_xml(xml_str, measures_per_line=measures_per_line, has_anacrusis=has_anacrusis)

def normalize_score_measures(s: stream.Score) -> stream.Score:
    ts_list = s.recurse().getElementsByClass("TimeSignature")
    ts_orig = ts_list[0] if ts_list else None
    expected_bar_ql = float(ts_orig.barDuration.quarterLength) if ts_orig else 4.0

    parts = list(s.parts) if s.parts else [s]
    for p in parts:
        measures = list(p.getElementsByClass(stream.Measure))
        if not measures:
            continue

        raw_bars = []
        for m in measures:
            clean_items = []
            for el in m.notesAndRests:
                ql = round(float(el.quarterLength), 4)
                if ql <= 0:
                    continue
                if isinstance(el, note.Note):
                    new_el = note.Note(el.pitch, quarterLength=ql)
                    if el.tie is not None:
                        new_el.tie = tie.Tie(el.tie.type)
                    clean_items.append(new_el)
                elif isinstance(el, chord.Chord):
                    new_el = chord.Chord(el.pitches, quarterLength=ql)
                    if el.tie is not None:
                        new_el.tie = tie.Tie(el.tie.type)
                    clean_items.append(new_el)
                elif isinstance(el, note.Rest):
                    clean_items.append(note.Rest(quarterLength=ql))
            if clean_items:
                raw_bars.append((m, clean_items, m))

        merged_bars = []
        for orig_m, items, end_m in raw_bars:
            bar_ql = round(sum(x.quarterLength for x in items), 4)
            if merged_bars:
                prev_orig_m, prev_items, _ = merged_bars[-1]
                prev_ql = round(sum(x.quarterLength for x in prev_items), 4)
                if len(merged_bars) > 1 and prev_ql < expected_bar_ql and round(prev_ql + bar_ql, 4) <= expected_bar_ql:
                    prev_items.extend(items)
                    merged_bars[-1] = (prev_orig_m, prev_items, orig_m)
                    continue
            merged_bars.append((orig_m, items, end_m))

        old_to_new_measure = {}
        for m in measures:
            p.remove(m)

        for idx, (orig_m, items, end_m) in enumerate(merged_bars):
            clean_m = stream.Measure(number=idx + 1)
            old_to_new_measure[id(orig_m)] = clean_m
            old_to_new_measure[id(end_m)] = clean_m

            if idx == 0:
                for meta_el in orig_m.getElementsByClass(["Clef", "KeySignature", "TimeSignature"]):
                    clean_m.insert(0, meta_el)

            if orig_m.leftBarline is not None:
                clean_m.leftBarline = orig_m.leftBarline
            if end_m.rightBarline is not None:
                clean_m.rightBarline = end_m.rightBarline

            for expr in orig_m.getElementsByClass([dynamics.Dynamic, repeat.RepeatExpression]):
                clean_m.insert(expr.offset, expr)

            cur_off = 0.0
            for item in items:
                clean_m.insert(cur_off, item)
                cur_off = round(cur_off + item.quarterLength, 4)

            clean_m.duration.quarterLength = cur_off

            if idx == 0 and 0 < cur_off < expected_bar_ql:
                clean_m.padAsAnacrusis()

            p.append(clean_m)

        for rb in list(p.getElementsByClass(spanner.RepeatBracket)):
            new_targets = [
                old_to_new_measure[id(old_m)]
                for old_m in rb.getSpannedElements()
                if id(old_m) in old_to_new_measure
            ]
            if new_targets:
                rb.replaceSpannedElement(rb.getSpannedElements()[0], new_targets[0])

    return s


def detect_and_inject_repeats(img_path: str, score_obj: stream.Score) -> stream.Score:
    try:
        import numpy as np
        from PIL import Image

        im = Image.open(img_path).convert("L")
        arr = np.array(im)
        ink = (arr < 140).astype(np.uint8)
        h, w = ink.shape

        parts = list(score_obj.parts)
        if not parts:
            return score_obj
        measures = list(parts[0].getElementsByClass(stream.Measure))
        if len(measures) < 2:
            return score_obj

        row_sums = ink.sum(axis=1)
        staff_rows = np.where(row_sums > w * 0.45)[0]
        if len(staff_rows) == 0:
            return score_obj

        systems = []
        start_y = staff_rows[0]
        prev_y = staff_rows[0]
        for y in staff_rows[1:]:
            if y - prev_y > 35:
                systems.append((start_y, prev_y))
                start_y = y
            prev_y = y
        systems.append((start_y, prev_y))

        detected_barlines = []
        for (y_top, y_bot) in systems:
            staff_h = max(20, y_bot - y_top)
            dot_y1 = int(y_top + staff_h * 0.37)
            dot_y2 = int(y_top + staff_h * 0.63)

            col_ink = ink[y_top : y_bot + 1, :].sum(axis=0)
            bar_cols = np.where(col_ink >= staff_h * 0.85)[0]
            if len(bar_cols) == 0:
                continue

            bar_groups = []
            g_start = bar_cols[0]
            g_prev = bar_cols[0]
            for x in bar_cols[1:]:
                if x - g_prev > 12:
                    bar_groups.append((g_start, g_prev))
                    g_start = x
                g_prev = x
            bar_groups.append((g_start, g_prev))

            if len(bar_groups) > 1 and bar_groups[0][0] < w * 0.08:
                bar_groups = bar_groups[1:]

            for (bx1, bx2) in bar_groups:
                thickness = bx2 - bx1 + 1
                left_dots = False
                right_dots = False

                if thickness >= 3:
                    rx1, rx2 = min(w - 1, bx2 + 3), min(w, bx2 + 18)
                    if rx2 > rx1:
                        if ink[dot_y1 - 3 : dot_y1 + 4, rx1:rx2].sum() >= 5 and ink[dot_y2 - 3 : dot_y2 + 4, rx1:rx2].sum() >= 5:
                            right_dots = True

                    lx1, lx2 = max(0, bx1 - 18), max(0, bx1 - 2)
                    if lx2 > lx1:
                        if ink[dot_y1 - 3 : dot_y1 + 4, lx1:lx2].sum() >= 5 and ink[dot_y2 - 3 : dot_y2 + 4, lx1:lx2].sum() >= 5:
                            left_dots = True

                vy1 = max(0, y_top - 48)
                vy2 = max(1, y_top - 10)
                vx1 = min(w - 1, bx2 + 2)
                vx2 = min(w, bx2 + 95)
                has_volta = False
                if vx2 > vx1 and vy2 > vy1:
                    band = ink[vy1:vy2, vx1:vx2]
                    if (band.sum(axis=1).max() if band.size > 0 else 0) >= 45:
                        has_volta = True

                detected_barlines.append({
                    "left_dots": left_dots,
                    "right_dots": right_dots,
                    "has_volta": has_volta,
                })

        volta_count = 0
        volta_1_measures = []
        volta_2_measures = []

        for idx, b_info in enumerate(detected_barlines):
            left_m_idx = min(idx, len(measures) - 1)
            right_m_idx = min(idx + 1, len(measures) - 1)

            if b_info["right_dots"]:
                measures[right_m_idx].leftBarline = bar.Repeat(direction="start")
            if b_info["left_dots"]:
                measures[left_m_idx].rightBarline = bar.Repeat(direction="end")
            if b_info["has_volta"]:
                volta_count += 1
                if volta_count == 1:
                    volta_1_measures.append(measures[right_m_idx])
                elif volta_count == 2:
                    volta_2_measures.append(measures[right_m_idx])

        if volta_1_measures:
            parts[0].insert(0, spanner.RepeatBracket(volta_1_measures, number="1"))
        if volta_2_measures:
            parts[0].insert(0, spanner.RepeatBracket(volta_2_measures, number="2"))
    except Exception:
        pass

    return score_obj


def find_closest_pitch(pitch_name: str, min_midi: int, max_midi: int, target_midi: int) -> pitch.Pitch:
    candidates = []
    for octv in range(1, 8):
        p = pitch.Pitch(f"{pitch_name}{octv}")
        if min_midi <= p.midi <= max_midi:
            candidates.append(p)
    if not candidates:
        for octv in range(1, 8):
            p = pitch.Pitch(f"{pitch_name}{octv}")
            if abs(p.midi - target_midi) <= 18:
                candidates.append(p)
    if not candidates:
        return pitch.Pitch(midi=max(min_midi, min(max_midi, target_midi)))
    return min(candidates, key=lambda x: abs(x.midi - target_midi))


def extract_melody_from_element(el):
    if isinstance(el, note.Note):
        return el
    if isinstance(el, chord.Chord) and el.pitches:
        top_pitch = el.sortAscending().pitches[-1]
        n = note.Note(top_pitch, quarterLength=el.quarterLength)
        if el.tie is not None:
            n.tie = tie.Tie(el.tie.type)
        return n
    return None


def suggest_measure_chords(s: stream.Score, analyzed_key: key.Key) -> List[str]:
    measures = list(s.recurse().getElementsByClass(stream.Measure))
    if not measures:
        return ["C"]

    seen_nums = set()
    unique_measures = []
    for m in measures:
        if m.number not in seen_nums:
            seen_nums.add(m.number)
            unique_measures.append(m)

    # 다이아토닉 1~6도 코드 후보 생성
    deg_chords = {}
    deg_triads = {}
    for deg in (1, 2, 3, 4, 5, 6):
        r = analyzed_key.pitchFromDegree(deg)
        t = analyzed_key.pitchFromDegree(((deg + 1) % 7) + 1)
        f = analyzed_key.pitchFromDegree(((deg + 3) % 7) + 1)
        deg_triads[deg] = {r.name, t.name, f.name}
        iv_third = interval.Interval(r, t).semitones % 12
        suffix = "m" if iv_third == 3 else ("dim" if iv_third == 6 else "")
        deg_chords[deg] = f"{r.name}{suffix}".replace("-", "b")

    result = []
    total = len(unique_measures)
    prev_deg = 1

    for idx, m in enumerate(unique_measures):
        if idx == total - 1:
            result.append(deg_chords[1])
            continue

        deg_weights = {d: 0.0 for d in (1, 2, 3, 4, 5, 6)}
        beat_pos = 0.0
        for el in m.recurse().notesAndRests:
            m_note = extract_melody_from_element(el)
            w = float(el.quarterLength)
            if m_note is not None:
                is_strong = (round(beat_pos % 1.5, 2) == 0.0) or (round(beat_pos % 1.0, 2) == 0.0)
                accent = 1.6 if is_strong else 0.8
                p_name = m_note.pitch.name
                for d in (1, 2, 3, 4, 5, 6):
                    if p_name in deg_triads[d]:
                        deg_weights[d] += w * accent
                        # 근음/3음 일치 시 가산점
                        if p_name == analyzed_key.pitchFromDegree(d).name:
                            deg_weights[d] += w * 0.4
            beat_pos += w

        # 종지 직전 마디는 V(5도) 또는 IV(4도) 유도
        if idx == total - 2:
            deg_weights[5] += 2.5
            deg_weights[4] += 1.0

        # 동일 코드 연속 반복 약간 감점하여 자연스러운 진행 유도
        if idx > 0:
            deg_weights[prev_deg] *= 0.82

        best_deg = max((1, 2, 3, 4, 5, 6), key=lambda d: deg_weights[d])
        if deg_weights[best_deg] <= 0:
            best_deg = 1
        prev_deg = best_deg
        result.append(deg_chords[best_deg])

    return result


def build_piano_accompaniment_parts(
    ref_measures: List[stream.Measure],
    final_chords: List[str],
    analyzed_key: key.Key,
    current_sharps: int,
    ts_orig,
    style: str,
):
    piano_rh = stream.Part(id="Piano_RH")
    piano_lh = stream.Part(id="Piano_LH")
    piano_rh.partName = "Piano (RH)"
    piano_lh.partName = "Piano (LH)"

    total_m = len(ref_measures)
    default_root = analyzed_key.pitchFromDegree(1).name
    default_third = analyzed_key.pitchFromDegree(3).name
    default_fifth = analyzed_key.pitchFromDegree(5).name

    for idx, ref_m in enumerate(ref_measures):
        m_num = idx + 1
        m_rh = stream.Measure(number=m_num)
        m_lh = stream.Measure(number=m_num)

        if idx == 0:
            m_rh.insert(0, clef.TrebleClef())
            m_lh.insert(0, clef.BassClef())
            for pm in (m_rh, m_lh):
                pm.append(key.KeySignature(current_sharps))
                if ts_orig:
                    pm.append(ts_orig)

        bar_len = sum(el.quarterLength for el in ref_m.notesAndRests)
        if bar_len <= 0:
            bar_len = ts_orig.barDuration.quarterLength if ts_orig else 4.0

        c_str = final_chords[idx] if idx < len(final_chords) and final_chords[idx] else ""
        triad = []
        if c_str:
            try:
                cs = harmony.ChordSymbol(c_str.replace("b", "-"))
                if cs.pitches:
                    triad = [p.name for p in cs.pitches[:3]]
            except Exception:
                triad = []
        if len(triad) < 3:
            triad = [default_root, default_third, default_fifth]

        root_n, third_n, fifth_n = triad[0], triad[1], triad[2]

        lh_root = find_closest_pitch(root_n, 36, 48, 42)
        lh_fifth = find_closest_pitch(fifth_n, lh_root.midi + 5, 55, lh_root.midi + 7)
        lh_oct = pitch.Pitch(midi=min(60, lh_root.midi + 12))

        rh_root = find_closest_pitch(root_n, 58, 69, 62)
        rh_third = find_closest_pitch(third_n, 60, 72, 65)
        rh_fifth = find_closest_pitch(fifth_n, 62, 74, 68)

        is_last = idx == total_m - 1

        if is_last or bar_len <= 1.5:
            m_rh.append(chord.Chord([rh_root, rh_third, rh_fifth], quarterLength=bar_len))
            m_lh.append(note.Note(lh_root, quarterLength=bar_len))
        elif style == "arpeggio":
            step = 0.5
            num_steps = max(1, int(round(bar_len / step)))
            arp_pattern = [rh_root, rh_fifth, rh_third, rh_fifth, rh_root, rh_fifth, rh_third, rh_fifth]
            for s_i in range(num_steps):
                p_pick = arp_pattern[s_i % len(arp_pattern)]
                m_rh.append(note.Note(p_pick, quarterLength=step))

            if bar_len >= 4.0:
                m_lh.append(note.Note(lh_root, quarterLength=2.0))
                m_lh.append(note.Note(lh_fifth, quarterLength=1.0))
                m_lh.append(note.Note(lh_oct, quarterLength=bar_len - 3.0))
            elif bar_len >= 3.0:
                m_lh.append(note.Note(lh_root, quarterLength=1.0))
                m_lh.append(note.Note(lh_fifth, quarterLength=1.0))
                m_lh.append(note.Note(lh_oct, quarterLength=bar_len - 2.0))
            else:
                m_lh.append(note.Note(lh_root, quarterLength=bar_len))
        else:
            beats = max(1, int(round(bar_len)))
            rem = bar_len
            for b_i in range(beats):
                dur = 1.0 if rem >= 1.0 else rem
                if dur <= 0:
                    break
                m_rh.append(chord.Chord([rh_root, rh_third, rh_fifth], quarterLength=dur))
                rem -= dur

            if bar_len >= 4.0:
                m_lh.append(note.Note(lh_root, quarterLength=2.0))
                m_lh.append(note.Note(lh_fifth, quarterLength=bar_len - 2.0))
            elif bar_len >= 3.0:
                m_lh.append(note.Note(lh_root, quarterLength=1.0))
                m_lh.append(note.Note(lh_fifth, quarterLength=bar_len - 1.0))
            else:
                m_lh.append(note.Note(lh_root, quarterLength=bar_len))

        if idx == 0 and bar_len < (ts_orig.barDuration.quarterLength if ts_orig else 4.0):
            m_rh.padAsAnacrusis()
            m_lh.padAsAnacrusis()

        piano_rh.append(m_rh)
        piano_lh.append(m_lh)

    for p in (piano_rh, piano_lh):
        for n in p.recurse().notes:
            if isinstance(n, note.Note) and n.pitch.accidental is not None:
                n.pitch.accidental.displayStatus = None
            elif isinstance(n, chord.Chord):
                for p_item in n.pitches:
                    if p_item.accidental is not None:
                        p_item.accidental.displayStatus = None
        p.makeAccidentals(inPlace=True)

    return piano_rh, piano_lh


def review_and_refine_satb(
    soprano: stream.Part,
    alto: stream.Part,
    tenor: stream.Part,
    bass: stream.Part,
    note_triads: List[List[str]],
    analyzed_key: key.Key,
    sop_avg_midi: float,
):
    s_notes = [n for n in soprano.recurse().notesAndRests if isinstance(n, note.Note)]
    a_notes = [n for n in alto.recurse().notesAndRests if isinstance(n, note.Note)]
    t_notes = [n for n in tenor.recurse().notesAndRests if isinstance(n, note.Note)]
    b_notes = [n for n in bass.recurse().notesAndRests if isinstance(n, note.Note)]

    count = min(len(s_notes), len(a_notes), len(t_notes), len(b_notes), len(note_triads))
    if count == 0:
        return

    diatonic_names = {p.name for p in analyzed_key.getPitches()}

    is_low_sop = sop_avg_midi < 67
    a_min, a_max = (45, 67) if is_low_sop else (50, 74)
    t_min, t_max = (40, 58) if is_low_sop else (46, 63)
    b_min, b_max = (34, 52) if is_low_sop else (40, 58)

    def pick_clean_chord_tone(
        allowed_names: List[str],
        target_midi: int,
        min_m: int,
        max_m: int,
        avoid_midis: List[int],
        prefer_name: str = "",
    ) -> pitch.Pitch:
        clean_names = [nm for nm in allowed_names if nm in diatonic_names] or allowed_names
        best_p = None
        best_score = 99999
        for name in clean_names:
            for octv in range(2, 6):
                cand = pitch.Pitch(f"{name}{octv}")
                if not (min_m <= cand.midi <= max_m):
                    continue
                penalty = 0
                for av in avoid_midis:
                    diff = abs(cand.midi - av)
                    if diff in (0, 1, 2, 6):
                        penalty += 80
                bonus = -15 if (prefer_name and name == prefer_name) else 0
                score = abs(cand.midi - target_midi) + penalty + bonus
                if score < best_score:
                    best_score = score
                    best_p = cand
        if best_p is not None:
            return best_p
        return find_closest_pitch(clean_names[0], min_m, max_m, target_midi)

    for i in range(count):
        sn = s_notes[i]
        an = a_notes[i]
        tn = t_notes[i]
        bn = b_notes[i]
        triad = note_triads[i]
        root_name, third_name, fifth_name = triad[0], triad[1], triad[2]

        if i > 0 and sn.tie is not None and sn.tie.type in ("continue", "stop"):
            an.pitch = pitch.Pitch(midi=a_notes[i - 1].pitch.midi)
            tn.pitch = pitch.Pitch(midi=t_notes[i - 1].pitch.midi)
            bn.pitch = pitch.Pitch(midi=b_notes[i - 1].pitch.midi)
            continue

        s_m = sn.pitch.midi

        alto_invalid = (
            an.pitch.name not in diatonic_names
            or an.pitch.midi >= s_m - 2
            or an.pitch.midi < s_m - 11
            or abs(s_m - an.pitch.midi) in (1, 2, 6)
        )
        if alto_invalid:
            target_a = a_notes[i - 1].pitch.midi if i > 0 else (s_m - 5)
            prefer_a = third_name if sn.pitch.name != third_name else fifth_name
            an.pitch = pick_clean_chord_tone(triad, target_a, a_min, min(a_max, s_m - 3), [s_m], prefer_a)

        tenor_invalid = (
            tn.pitch.name not in diatonic_names
            or tn.pitch.midi >= an.pitch.midi - 2
            or tn.pitch.midi < an.pitch.midi - 12
            or abs(an.pitch.midi - tn.pitch.midi) in (1, 2, 6)
        )
        if tenor_invalid:
            target_t = t_notes[i - 1].pitch.midi if i > 0 else (an.pitch.midi - 5)
            tn.pitch = pick_clean_chord_tone(
                triad, target_t, t_min, min(t_max, an.pitch.midi - 3), [s_m, an.pitch.midi]
            )

        bass_invalid = (
            bn.pitch.name not in diatonic_names
            or bn.pitch.midi >= tn.pitch.midi - 3
            or abs(tn.pitch.midi - bn.pitch.midi) in (1, 2, 6)
        )
        if bass_invalid:
            target_b = b_notes[i - 1].pitch.midi if i > 0 else (tn.pitch.midi - 7)
            bn.pitch = pick_clean_chord_tone(
                [root_name], target_b, b_min, min(b_max, tn.pitch.midi - 4), [tn.pitch.midi]
            )

        present_names = {sn.pitch.name, an.pitch.name, tn.pitch.name, bn.pitch.name}
        if third_name not in present_names and third_name in diatonic_names:
            if an.pitch.name == sn.pitch.name:
                an.pitch = pick_clean_chord_tone([third_name], an.pitch.midi, a_min, min(a_max, s_m - 3), [s_m, tn.pitch.midi])
            else:
                tn.pitch = pick_clean_chord_tone(
                    [third_name], tn.pitch.midi, max(t_min, bn.pitch.midi + 4), min(t_max, an.pitch.midi - 3), [s_m, an.pitch.midi, bn.pitch.midi]
                )

        if i > 0:
            prev_a = a_notes[i - 1].pitch.midi
            prev_t = t_notes[i - 1].pitch.midi
            if abs(an.pitch.midi - prev_a) >= 7:
                an.pitch = pick_clean_chord_tone(triad, prev_a, a_min, min(a_max, s_m - 3), [s_m, tn.pitch.midi])
            if abs(tn.pitch.midi - prev_t) >= 7:
                tn.pitch = pick_clean_chord_tone(
                    triad,
                    prev_t,
                    max(t_min, bn.pitch.midi + 4),
                    min(t_max, an.pitch.midi - 3),
                    [s_m, an.pitch.midi, bn.pitch.midi],
                )


@app.get("/api/sample")
@app.get("/api/default-score")
async def get_sample_score():
    s = stream.Score()
    s.metadata = metadata.Metadata()
    s.metadata.title = "C Major Sample Melody"
    s.metadata.composer = "AI Smart Score Studio"

    p = stream.Part()
    p.partName = "Melody"

    notes_data = [
        ("C4", 1.0), ("D4", 1.0), ("E4", 1.0), ("G4", 1.0),
        ("A4", 1.0), ("G4", 1.0), ("E4", 2.0),
        ("F4", 1.0), ("E4", 1.0), ("D4", 1.0), ("C4", 1.0),
        ("D4", 2.0), ("C4", 2.0),
    ]

    m = stream.Measure(number=1)
    m.append(clef.TrebleClef())
    m.append(key.KeySignature(0))

    beat_count = 0.0
    m_num = 1
    for pitch_str, dur in notes_data:
        if beat_count >= 4.0:
            p.append(m)
            m_num += 1
            m = stream.Measure(number=m_num)
            beat_count = 0.0
        m.append(note.Note(pitch_str, quarterLength=dur))
        beat_count += dur
    if len(m) > 0:
        p.append(m)

    s.append(p)
    analyzed = s.analyze("key")
    chords = suggest_measure_chords(s, analyzed)
    return {
        "xml": score_to_xml_string(s, measures_per_line=4),
        "key": f"{analyzed.tonic.name} {analyzed.mode}",
        "chords": chords,
    }



import threading
_WORKER_LOCK = threading.Lock()

def delegate_omr_to_worker(img_path: str) -> str | None:
    worker_url = os.environ.get("OMR_WORKER_URL", "").strip().rstrip("/")
    if not worker_url:
        return None
    import uuid, json, time, urllib.request
    boundary = f"----WebKitFormBoundary{uuid.uuid4().hex}"
    filename = os.path.basename(img_path)
    with open(img_path, "rb") as f:
        file_bytes = f.read()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    # 1. Cloudflare 100초(HTTP 524) 제한 우회를 위해 비동기 접수(/api/upload/async) 사용
    req = urllib.request.Request(
        f"{worker_url}/api/upload/async",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "SmartScoreStudio-Gateway/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60.0) as resp:
        submit_data = json.loads(resp.read().decode("utf-8"))
    job_id = submit_data.get("job_id")
    if not job_id:
        return submit_data.get("xml")

    # 2. 3초 간격 짧은 폴링으로 완료 대기 (매 요청이 0.2초 내 응답하므로 HTTP 524 원천 차단)
    deadline = time.time() + 600.0
    while time.time() < deadline:
        time.sleep(3.0)
        poll_req = urllib.request.Request(
            f"{worker_url}/api/jobs/{job_id}",
            headers={"User-Agent": "SmartScoreStudio-Gateway/1.0"},
            method="GET",
        )
        with urllib.request.urlopen(poll_req, timeout=30.0) as poll_resp:
            job_data = json.loads(poll_resp.read().decode("utf-8"))
        status = job_data.get("status")
        if status == "done":
            res = job_data.get("result") if isinstance(job_data.get("result"), dict) else {}
            data = job_data.get("data") if isinstance(job_data.get("data"), dict) else {}
            xml_out = job_data.get("xml") or res.get("xml") or data.get("xml")
            if not xml_out:
                raise RuntimeError(f"워커 응답에 xml 키가 없습니다. keys={list(job_data.keys())}")
            return xml_out
        if status == "error":
            raise RuntimeError(job_data.get("error") or "원격 OMR 워커 처리 오류")
    raise RuntimeError("원격 OMR 워커 비동기 작업 대기 시간(600초) 초과")

def _detect_true_staves(ink):
    """실제 5줄 오선(System) 영역만 정확히 검출합니다."""
    import numpy as np
    h, w = ink.shape
    row_sums = np.sum(ink, axis=1)
    staff_rows = np.where(row_sums > w * 0.42)[0]
    if len(staff_rows) < 5:
        return []

    raw_groups = []
    st = pr = int(staff_rows[0])
    for r in staff_rows[1:]:
        r = int(r)
        if r - pr > max(18, int(h * 0.015)):
            raw_groups.append((st, pr))
            st = r
        pr = r
    raw_groups.append((st, pr))

    true_systems = []
    for g_top, g_bot in raw_groups:
        if (g_bot - g_top) >= 18:
            count_rows = np.sum((staff_rows >= g_top) & (staff_rows <= g_bot))
            if count_rows >= 4:
                true_systems.append((g_top, g_bot))
    return true_systems


def clean_lyrics_and_chords(pil_img, return_voltas: bool = False):
    """
    1) 제목 제거 -> 2) 작사·작곡자 제거 -> 3) 가사 제거 -> 4) 기타코드 제거(┌1. / ┌2. 볼타 괄호만 보존)
    검출된 볼타는 (sys_idx, x_ratio)로 반환해 실제 MusicXML 줄바꿈 마디 번호와 1:1 매핑합니다.
    """
    from PIL import Image
    import numpy as np

    rgb = np.array(pil_img.convert("RGB"))
    gray = np.array(pil_img.convert("L"))
    h, w = gray.shape
    ink = gray < 210

    systems = _detect_true_staves(ink)
    if not systems:
        return (pil_img, []) if return_voltas else pil_img

    cleaned = rgb.copy()

    # 1·2단계: 제목 및 작사·작곡자 헤더 제거
    first_top, first_bot = systems[0]
    first_sh = max(20, first_bot - first_top)
    header_cut_y = max(0, first_top - int(first_sh * 1.75))
    if header_cut_y > 0:
        cleaned[0:header_cut_y, :] = 255
        ink[0:header_cut_y, :] = False

    detected_voltas = []

    for idx, (s_top, s_bot) in enumerate(systems):
        sh = max(20, s_bot - s_top)

        prev_bot = systems[idx - 1][1] if idx > 0 else header_cut_y
        next_top = systems[idx + 1][0] if idx + 1 < len(systems) else h

        band_top = max(header_cut_y, prev_bot + int(sh * 0.45)) if idx > 0 else header_cut_y
        band_bot = min(h, (s_bot + next_top) // 2) if idx + 1 < len(systems) else min(h, s_bot + int(sh * 1.8))

        # 3단계: 가사 제거 (오선과 연결된 음표 기둥/덧줄은 보존하고 독립된 가사 글자만 s_bot+0.24*sh부터 정밀 제거)
        lyric_probe_top = max(s_bot + 2, s_bot + int(sh * 0.24))
        hard_cut_y = min(band_bot, s_bot + int(sh * 0.52))
        if hard_cut_y < band_bot:
            cleaned[hard_cut_y:band_bot, :] = 255
            ink[hard_cut_y:band_bot, :] = False
        if lyric_probe_top < hard_cut_y:
            l_zone = ink[s_bot:hard_cut_y, :]
            lzh, lzw = l_zone.shape
            l_vis = np.zeros((lzh, lzw), dtype=bool)
            lys, lxs = np.where(l_zone)
            for sy, sx in zip(lys, lxs):
                if l_vis[sy, sx]:
                    continue
                stk = [(int(sy), int(sx))]
                l_vis[sy, sx] = True
                comp = []
                touches_staff = False
                while stk:
                    cy, cx = stk.pop()
                    comp.append((cy, cx))
                    if cy <= 2:
                        touches_staff = True
                    for ny in range(max(0, cy - 1), min(lzh, cy + 2)):
                        for nx in range(max(0, cx - 1), min(lzw, cx + 2)):
                            if l_zone[ny, nx] and not l_vis[ny, nx]:
                                l_vis[ny, nx] = True
                                stk.append((ny, nx))
                if not touches_staff:
                    for py, px in comp:
                        if s_bot + py >= lyric_probe_top:
                            cleaned[s_bot + py, px] = 255
                            ink[s_bot + py, px] = False

        # 4단계: 기타코드 제거 & 오선 위쪽 볼타 괄호(┌──)만 검출
        chord_bot_y = max(band_top, s_top - int(sh * 0.35))
        sys_volta = None
        if band_top < chord_bot_y:
            zone = ink[band_top:chord_bot_y, :]
            zh, zw = zone.shape
            visited = np.zeros((zh, zw), dtype=bool)
            keep_zone = np.zeros((zh, zw), dtype=bool)

            ys, xs = np.where(zone)
            for sy, sx in zip(ys, xs):
                if visited[sy, sx]:
                    continue
                stack = [(int(sy), int(sx))]
                visited[sy, sx] = True
                comp = []
                min_x = max_x = int(sx)
                min_y = max_y = int(sy)
                while stack:
                    cy, cx = stack.pop()
                    comp.append((cy, cx))
                    if cx < min_x: min_x = cx
                    if cx > max_x: max_x = cx
                    if cy < min_y: min_y = cy
                    if cy > max_y: max_y = cy
                    for ny in range(max(0, cy - 1), min(zh, cy + 2)):
                        for nx in range(max(0, cx - 1), min(zw, cx + 2)):
                            if zone[ny, nx] and not visited[ny, nx]:
                                visited[ny, nx] = True
                                stack.append((ny, nx))

                comp_w = max_x - min_x + 1
                comp_h = max_y - min_y + 1

                if comp_w >= int(sh * 0.65) and 3 <= comp_h <= int(sh * 0.85):
                    top_bar_xs = len(set(px for py, px in comp if py <= min_y + 3))
                    ink_density = len(comp) / float(max(1, comp_w * comp_h))
                    right_leg_pixels = sum(1 for py, px in comp if px >= max_x - 3 and py > min_y + 3)
                    if top_bar_xs >= comp_w * 0.65 and ink_density < 0.48 and right_leg_pixels <= 3:
                        for py, px in comp:
                            keep_zone[py, px] = True
                        num_x1 = max(0, min_x)
                        num_x2 = min(zw, min_x + int(sh * 0.85))
                        num_y1 = max(0, min_y)
                        num_y2 = min(zh, min_y + int(sh * 0.75))
                        keep_zone[num_y1:num_y2, num_x1:num_x2] = True

                        cand = {
                            "sys_idx": idx,
                            "x_ratio": round(min_x / float(max(1, w)), 3),
                            "width": comp_w,
                        }
                        if sys_volta is None or cand["width"] > sys_volta["width"]:
                            sys_volta = cand

            sub_clean = cleaned[band_top:chord_bot_y, :]
            sub_clean[~keep_zone] = 255
            cleaned[band_top:chord_bot_y, :] = sub_clean

        if sys_volta is not None:
            detected_voltas.append(sys_volta)

    out_img = Image.fromarray(cleaned)
    return (out_img, detected_voltas) if return_voltas else out_img


def inject_voltas_into_xml(xml_str: str, scan_img_path: str | None) -> str:
    """
    검출된 볼타(sys_idx, x_ratio)를 실제 MusicXML의 줄바꿈(<print new-system="yes"/>) 단 구조에 매핑해
    정확한 시작 마디에서 1마디 길이로 열고 닫습니다.
    """
    if not scan_img_path:
        return xml_str
    try:
        from PIL import Image
        import xml.etree.ElementTree as ET

        im = Image.open(scan_img_path).convert("RGB")
        _, voltas = clean_lyrics_and_chords(im, return_voltas=True)
        print(f"[VOLTA DEBUG] detected={voltas}", flush=True)
        if not voltas:
            return xml_str

        root = ET.fromstring(xml_str)
        part = None
        for el in root.iter():
            if el.tag.split("}")[-1] == "part":
                part = el
                break
        if part is None:
            return xml_str

        # MusicXML의 <print new-system="yes"/> 기준으로 단별 마디 목록 구성
        xml_systems = [[]]
        for m in list(part):
            if m.tag.split("}")[-1] != "measure":
                continue
            has_new_sys = False
            for child in list(m):
                if child.tag.split("}")[-1] == "print" and child.get("new-system") == "yes":
                    has_new_sys = True
                    break
            if has_new_sys and xml_systems[-1]:
                xml_systems.append([])
            xml_systems[-1].append(m)

        # 도돌이표(repeat)가 있는 단 주변만 허용
        rep_sys_indices = []
        for s_i, m_list in enumerate(xml_systems):
            for m in m_list:
                for el in m.iter():
                    if el.tag.split("}")[-1] == "repeat":
                        rep_sys_indices.append(s_i)
        if rep_sys_indices:
            max_rep_sys = max(rep_sys_indices)
            voltas = [v for v in voltas if v["sys_idx"] <= max_rep_sys + 1]
        if not voltas:
            return xml_str

        # 기존 ending 태그가 있다면 중복 방지를 위해 정리
        for bl in root.iter():
            if bl.tag.split("}")[-1] == "barline":
                for ch in list(bl):
                    if ch.tag.split("}")[-1] == "ending":
                        bl.remove(ch)

        used_measures = set()
        for v_idx, v in enumerate(voltas[:2], start=1):
            s_i = v["sys_idx"]
            if s_i >= len(xml_systems) or not xml_systems[s_i]:
                continue
            sys_measures = xml_systems[s_i]
            # x_ratio(0.0~1.0)를 해당 단의 마디 인덱스로 변환 (왼쪽 끝이면 0번째 마디)
            x_r = max(0.0, min(0.99, (v["x_ratio"] - 0.08) / 0.88))
            m_offset = min(len(sys_measures) - 1, int(x_r * len(sys_measures)))
            target_m = sys_measures[m_offset]
            if id(target_m) in used_measures:
                continue
            used_measures.add(id(target_m))
            end_type = "stop" if v_idx == 1 else "discontinue"

            # 1) 마디 맨 앞(location="left")에서 볼타 시작
            left_bl = None
            for child in list(target_m):
                if child.tag.split("}")[-1] == "barline" and child.get("location") == "left":
                    left_bl = child
                    break
            if left_bl is None:
                left_bl = ET.Element("barline", {"location": "left"})
                target_m.insert(0, left_bl)
            left_bl.append(ET.Element("ending", {
                "number": str(v_idx),
                "type": "start",
                "end-length": "15",
            }))

            # 2) 같은 마디 맨 끝(location="right")에서 볼타 즉시 종료 (1마디 고정)
            right_bl = None
            for child in list(target_m):
                if child.tag.split("}")[-1] == "barline" and child.get("location") == "right":
                    right_bl = child
                    break
            if right_bl is None:
                right_bl = ET.Element("barline", {"location": "right"})
                bs = ET.Element("bar-style")
                bs.text = "regular"
                right_bl.append(bs)
                target_m.append(right_bl)
            else:
                has_bs = any(c.tag.split("}")[-1] == "bar-style" for c in list(right_bl))
                if not has_bs:
                    bs = ET.Element("bar-style")
                    bs.text = "regular"
                    right_bl.insert(0, bs)

            right_bl.append(ET.Element("ending", {
                "number": str(v_idx),
                "type": end_type,
                "end-length": "15",
            }))

        return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode")
    except Exception:
        return xml_str


def enhance_score_image(pil_img):
    """가사·기타코드가 제거된 순수 악보를 가로 2600px 이상으로 선명하게 확대합니다."""
    from PIL import Image, ImageFilter, ImageOps
    import numpy as np

    w, h = pil_img.size
    target_w = 1500
    if w < target_w:
        scale = target_w / float(w)
        pil_img = pil_img.resize((target_w, int(h * scale)), Image.Resampling.LANCZOS)

    gray = pil_img.convert("L")
    sharp = gray.filter(ImageFilter.UnsharpMask(radius=1.8, percent=150, threshold=3))
    sharp = ImageOps.autocontrast(sharp, cutoff=2)
    arr = np.array(sharp)
    arr = np.where(arr > 215, 255, arr).astype(np.uint8)
    return Image.fromarray(arr).convert("RGB")


def split_score_into_chunks(img_path: str, work_dir: str) -> list[str]:
    """단(System) 단위로 정밀 분할 후 오선 높이가 최소 110px이 되도록 고배율 확대·선명화하여 OMR에 전달합니다."""
    from PIL import Image, ImageFilter, ImageOps
    import numpy as np

    try:
        pil_img = Image.open(img_path).convert("RGB")
    except Exception:
        return [img_path]

    def _upscale_and_sharpen(crop_im: Image.Image, est_sh: int) -> Image.Image:
        target_sh = 115.0
        scale = max(1.35, min(2.6, target_sh / float(max(20, est_sh))))
        nw = int(crop_im.width * scale)
        nh = int(crop_im.height * scale)
        up = crop_im.resize((nw, nh), Image.Resampling.LANCZOS)
        gray = ImageOps.grayscale(up)
        gray = ImageOps.autocontrast(gray, cutoff=1)
        sharp = gray.filter(ImageFilter.UnsharpMask(radius=1.4, percent=160, threshold=3))
        return sharp.convert("RGB")

    w, h = pil_img.size
    gray_arr = np.array(pil_img.convert("L"))
    binary = gray_arr < 190
    row_sums = np.sum(binary, axis=1)

    staff_rows = np.where(row_sums > w * 0.35)[0]
    if len(staff_rows) < 5 or h < w * 1.15:
        est_sh = max(30, int((staff_rows[-1] - staff_rows[0]) if len(staff_rows) >= 2 else 45))
        enhanced = _upscale_and_sharpen(pil_img, est_sh)
        out_p = os.path.join(work_dir, "chunk_00.png")
        enhanced.save(out_p)
        return [out_p]

    systems = []
    start_r = prev_r = int(staff_rows[0])
    for r in staff_rows[1:]:
        r = int(r)
        if r - prev_r > max(28, int(h * 0.022)):
            systems.append((start_r, prev_r))
            start_r = r
        prev_r = r
    systems.append((start_r, prev_r))

    if len(systems) <= 1:
        est_sh = max(30, systems[0][1] - systems[0][0]) if systems else 45
        enhanced = _upscale_and_sharpen(pil_img, est_sh)
        out_p = os.path.join(work_dir, "chunk_00.png")
        enhanced.save(out_p)
        return [out_p]

    # 고속 회사 PC 워커 활용 시 1단씩 고배율 확대 처리, 로컬 클라우드 시 2단씩 처리
    step = 1 if os.environ.get("OMR_WORKER_URL") else 2
    chunks = []
    for idx in range(0, len(systems), step):
        group = systems[idx:idx + step]
        top_sys = group[0][0]
        bot_sys = group[-1][1]
        est_sh = max(25, group[0][1] - group[0][0])

        y1 = max(0, top_sys - int(est_sh * 1.6)) if idx == 0 else max(0, (systems[idx - 1][1] + top_sys) // 2)
        y2 = min(h, bot_sys + int(est_sh * 1.4)) if idx + step >= len(systems) else min(h, (bot_sys + systems[idx + step][0]) // 2)

        crop = _upscale_and_sharpen(pil_img.crop((0, y1, w, y2)), est_sh)
        chunk_path = os.path.join(work_dir, f"chunk_{idx // step:02d}.png")
        crop.save(chunk_path)
        chunks.append(chunk_path)

    return chunks if chunks else [img_path]

def sanitize_omr_xml(xml_str: str) -> str:
    """homr 원본 인식 결과에서 8vb 오인식(태그 존재 또는 비정상적 3옥타브 이하 치우침) 시 +1 옥타브 복원합니다."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(xml_str)
    except Exception:
        return xml_str

    for part in root.iter():
        if part.tag.split("}")[-1] != "part":
            continue
        measures = [m for m in list(part) if m.tag.split("}")[-1] == "measure"]

        # 1) 명시적 clef-octave-change < 0 제거 및 옥타브 추적
        octave_shift = 0
        for m in measures:
            for attr in list(m):
                if attr.tag.split("}")[-1] == "attributes":
                    for clef in list(attr):
                        if clef.tag.split("}")[-1] == "clef":
                            oct_chg = 0
                            for ch in list(clef):
                                if ch.tag.split("}")[-1] == "clef-octave-change":
                                    try:
                                        oct_chg = int((ch.text or "0").strip())
                                    except ValueError:
                                        oct_chg = 0
                                    clef.remove(ch)
                            octave_shift = -oct_chg if oct_chg < 0 else 0
            if octave_shift != 0:
                for note in m.iter():
                    if note.tag.split("}")[-1] == "note":
                        for pitch in list(note):
                            if pitch.tag.split("}")[-1] == "pitch":
                                for oct_el in list(pitch):
                                    if oct_el.tag.split("}")[-1] == "octave" and oct_el.text:
                                        try:
                                            val = int(oct_el.text.strip())
                                            if val <= 4:
                                                oct_el.text = str(val + octave_shift)
                                        except ValueError:
                                            pass

        # 2) 태그 없이도 전체 음표의 75% 이상이 octave <= 3(가온도 아래 덧줄)으로 8vb 오인식된 경우 전체 +1 옥타브 복원
        oct_els = []
        for m in measures:
            for note in m.iter():
                if note.tag.split("}")[-1] == "note":
                    for pitch in list(note):
                        if pitch.tag.split("}")[-1] == "pitch":
                            for oct_el in list(pitch):
                                if oct_el.tag.split("}")[-1] == "octave" and oct_el.text:
                                    try:
                                        oct_els.append((oct_el, int(oct_el.text.strip())))
                                    except ValueError:
                                        pass
        if len(oct_els) >= 4:
            low_cnt = sum(1 for _, v in oct_els if v <= 3)
            if low_cnt / float(len(oct_els)) >= 0.70:
                for oct_el, v in oct_els:
                    oct_el.text = str(v + 1)

    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode")

def merge_musicxml_list(xml_list: list[str], work_dir: str) -> str:
    """music21 재변형 없이 homr이 생성한 원본 <measure>들을 XML 트리 수준에서 직접 이어 붙입니다."""
    if len(xml_list) == 1:
        return sanitize_omr_xml(xml_list[0])

    import xml.etree.ElementTree as ET
    base_root = ET.fromstring(xml_list[0])
    base_part = None
    for el in base_root.iter():
        if el.tag.split("}")[-1] == "part":
            base_part = el
            break

    if base_part is None:
        return sanitize_omr_xml(xml_list[0])

    measure_num = len([m for m in base_part if m.tag.split("}")[-1] == "measure"])

    for xml_str in xml_list[1:]:
        sub_root = ET.fromstring(xml_str)
        sub_part = None
        for el in sub_root.iter():
            if el.tag.split("}")[-1] == "part":
                sub_part = el
                break
        if sub_part is None:
            continue
        for m in list(sub_part):
            if m.tag.split("}")[-1] == "measure":
                measure_num += 1
                m.set("number", str(measure_num))
                # 두 번째 조각 이후 중복되는 첫 마디 박자표/조표(attributes) 정리
                for attr in list(m):
                    if attr.tag.split("}")[-1] == "attributes":
                        for sub_a in list(attr):
                            if sub_a.tag.split("}")[-1] in ("divisions", "key", "time", "clef"):
                                attr.remove(sub_a)
                base_part.append(m)

    return sanitize_omr_xml('<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(base_root, encoding="unicode"))


def run_homr_on_image(img_path: str, work_dir: str) -> str:
    import gc
    threads = "1" if os.environ.get("OMR_WORKER_URL") else "2"
    os.environ["OMP_NUM_THREADS"] = threads
    os.environ["MKL_NUM_THREADS"] = threads
    os.environ["OPENBLAS_NUM_THREADS"] = threads
    os.environ["ORT_INTRA_OP_NUM_THREADS"] = threads

    gc.collect()
    # 원본 전체 이미지가 들어왔을 때만 단 단위 분할 수행 (이미 분할된 chunk는 재분할 방지)
    if not os.path.basename(img_path).startswith("chunk_") and not os.environ.get("OMR_WORKER_URL"):
        chunks = split_score_into_chunks(img_path, work_dir)
        if len(chunks) > 1:
            xml_results = []
            for idx, c_path in enumerate(chunks):
                sub_dir = os.path.join(work_dir, f"sub_{idx:02d}")
                os.makedirs(sub_dir, exist_ok=True)
                xml_results.append(run_homr_on_image(c_path, sub_dir))
            return merge_musicxml_list(xml_results, work_dir)
    worker_url = os.environ.get("OMR_WORKER_URL", "").strip()
    if worker_url:
        try:
            delegated = delegate_omr_to_worker(img_path)
            if delegated:
                return delegated
            raise RuntimeError("OMR 워커가 빈 XML을 반환했습니다.")
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"OMR 워커({worker_url}) HTTP {he.code} 오류: {err_body}")
        except Exception as e:
            raise RuntimeError(f"OMR 워커({worker_url}) 연결 실패: {e}")
    # 회사 PC 등 로컬에 Audiveris가 설치되어 있으면 정통 OMR 엔진(Audiveris CLI) 최우선 실행
    audiveris_candidates = [
        os.environ.get("AUDIVERIS_PATH", ""),
        shutil.which("Audiveris"),
        shutil.which("audiveris"),
        r"C:\Program Files\Audiveris\Audiveris.exe",
        r"C:\Program Files\Audiveris\bin\Audiveris.exe",
        r"C:\Program Files (x86)\Audiveris\Audiveris.exe",
        r"C:\Program Files (x86)\Audiveris\bin\Audiveris.exe",
        r"C:\Audiveris\Audiveris.exe",
        r"C:\Audiveris\bin\Audiveris.exe",
    ]
    audiveris_exe = next((p for p in audiveris_candidates if p and os.path.exists(p)), None)
    if audiveris_exe:
        aud_out = os.path.join(work_dir, "audiveris_out")
        os.makedirs(aud_out, exist_ok=True)
        aud_cmd = [audiveris_exe, "-batch", "-export", "-output", aud_out, "--", img_path]
        aud_proc = subprocess.run(
            aud_cmd,
            cwd=work_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        mxl_files = sorted(Path(aud_out).rglob("*.mxl")) + sorted(Path(aud_out).rglob("*.musicxml")) + sorted(Path(aud_out).rglob("*.xml"))
        if mxl_files:
            target_f = mxl_files[0]
            if target_f.suffix.lower() == ".mxl":
                import zipfile
                with zipfile.ZipFile(target_f, "r") as zf:
                    xml_names = [n for n in zf.namelist() if n.endswith(".xml") and not n.startswith("META-INF")]
                    if xml_names:
                        return sanitize_omr_xml(zf.read(xml_names[0]).decode("utf-8", errors="replace"))
            else:
                return sanitize_omr_xml(target_f.read_text(encoding="utf-8", errors="replace"))
        else:
            err_tail = (aud_proc.stderr or aud_proc.stdout or "")[-400:]
            raise RuntimeError(f"Audiveris 악보 인식 실패: {err_tail}")
    elif os.name == "nt":
        raise RuntimeError("Windows 워커 PC에서 Audiveris.exe를 찾지 못했습니다. Audiveris 설치 경로를 확인해 주세요.")

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    homr_exe = shutil.which("homr")
    if homr_exe:
        cmd = [homr_exe, img_path]
    else:
        cmd = ["python", "-X", "utf8", "-m", "homr", img_path]

    omr_env = os.environ.copy()
    omr_env["OMP_NUM_THREADS"] = "1"
    omr_env["OPENBLAS_NUM_THREADS"] = "1"
    omr_env["MKL_NUM_THREADS"] = "1"
    omr_env["ORT_DISABLE_ALL_OPTIMIZATION"] = "1"
    try:
        from PIL import Image as _PILImage
        with _PILImage.open(img_path) as _im:
            if _im.width > 2800:
                _nh = int(_im.height * (2800.0 / _im.width))
                _im.convert("RGB").resize((2800, _nh)).save(img_path)
    except Exception:
        pass
    proc = subprocess.run(
        cmd,
        cwd=work_dir,
        env=omr_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    stem = os.path.splitext(os.path.basename(img_path))[0]
    candidates = [
        os.path.join(work_dir, f"{stem}.musicxml"),
        os.path.join(os.path.dirname(img_path), f"{stem}.musicxml"),
        ] + [os.path.join(work_dir, f) for f in os.listdir(work_dir) if f.endswith((".musicxml", ".xml"))]
    for c in candidates:
        if os.path.exists(c):
            with open(c, "r", encoding="utf-8") as xf:
                    return sanitize_omr_xml(xf.read())

    xml_files = sorted(Path(work_dir).glob("*.musicxml")) + sorted(Path(work_dir).glob("*.xml"))
    if not xml_files:
        err_msg = (proc.stderr or proc.stdout or "OMR 변환 결과 파일이 생성되지 않았습니다.")[-400:]
        raise RuntimeError(f"악보 이미지 인식 실패: {err_msg}")

    return xml_files[0].read_text(encoding="utf-8", errors="replace")


@app.post("/api/upload")
async def upload_score(file: UploadFile = File(...)):
    filename = file.filename or "uploaded_score"
    ext = Path(filename).suffix.lower()
    content = await file.read()

    with tempfile.TemporaryDirectory() as tmpdir:
        input_path = os.path.join(tmpdir, f"input_score{ext}")
        with open(input_path, "wb") as f:
            f.write(content)

        scan_img_path = None
        try:
            if ext in [".xml", ".musicxml", ".mxl", ".mid", ".midi"]:
                s = converter.parse(input_path)
            elif ext.lower() in [".png", ".jpg", ".jpeg", ".webp"]:
                from PIL import Image
                im = Image.open(input_path)
                if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
                    im = Image.alpha_composite(bg, im.convert("RGBA")).convert("RGB")
                else:
                    im = im.convert("RGB")

                max_w = 2600
                if im.width > max_w:
                    new_h = int(im.height * (max_w / im.width))
                    im = im.resize((max_w, new_h), Image.Resampling.LANCZOS)

                is_worker_chunk = Path(filename).name.startswith("chunk_")
                scan_img_path = os.path.join(tmpdir, "scan_input.png")
                im.save(scan_img_path, "PNG")

                clean_img_path = os.path.join(tmpdir, Path(filename).name if is_worker_chunk else "clean_input.png")
                im.save(clean_img_path, "PNG")

                xml_text = run_homr_on_image(clean_img_path, tmpdir)
                if is_worker_chunk and not os.environ.get("OMR_WORKER_URL"):
                    return {"xml": xml_text, "key": "C major", "chords": []}
                s = converter.parse(xml_text)
            elif ext == ".pdf":
                doc = fitz.open(input_path)
                if len(doc) == 0:
                    raise HTTPException(status_code=400, detail="빈 PDF 파일입니다.")
                page = doc[0]
                pix = page.get_pixmap(dpi=160)
                img_path = os.path.join(tmpdir, "page_1.png")
                pix.save(img_path)
                doc.close()
                scan_img_path = img_path

                xml_text = run_homr_on_image(img_path, tmpdir)
                s = converter.parse(xml_text)
            else:
                raise HTTPException(
                    status_code=400,
                    detail="지원하지 않는 파일 형식입니다. (PDF, PNG, JPG, XML, MusicXML, MIDI 지원)",
                )

            for p in s.parts:
                for idx, m in enumerate(p.getElementsByClass(stream.Measure), start=1):
                    m.number = idx

            parts = list(s.parts)
            if len(parts) > 1:
                valid_parts = [p for p in parts if len(p.recurse().notes) > 0]
                top_part = valid_parts[0] if valid_parts else parts[0]
                top_part.partName = "Soprano"
                top_part.partAbbreviation = "S"

                new_score = stream.Score()
                if s.metadata:
                    new_score.metadata = s.metadata
                new_score.insert(0, top_part)
                s = new_score

        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"악보 변환 오류: {str(e)}")

        if not isinstance(s, stream.Score):
            wrapper = stream.Score()
            wrapper.insert(0, s)
            s = wrapper

        s = normalize_score_measures(s)

        # 오인식(코드/크레센도/가사를 도돌이표 및 1·2번 괄호로 판별) 방지를 위해 수동 주입 비활성화
        # if scan_img_path:
        #     s = detect_and_inject_repeats(scan_img_path, s)

        if not s.metadata:
            s.metadata = metadata.Metadata()
        s.metadata.title = Path(filename).stem

        first_ks = s.recurse().getElementsByClass(key.KeySignature).first()
        detected_mode = s.analyze("key").mode
        if first_ks is not None:
            analyzed = first_ks.asKey(detected_mode)
        else:
            analyzed = s.analyze("key")

        chords = suggest_measure_chords(s, analyzed)
        final_xml = score_to_xml_string(s, measures_per_line=4)
        final_xml = inject_voltas_into_xml(final_xml, scan_img_path)
        return {
            "xml": final_xml,
            "key": f"{analyzed.tonic.name} {analyzed.mode}",
            "chords": chords,
        }


@app.post("/api/process")
async def process_score(
    xml_data: str = Form(...),
    semitones: int = Form(0),
    solfege_mode: str = Form("none"),
    make_satb: bool = Form(False),
    sop_octave_up: bool = Form(True),
    active_parts: str = Form("Soprano,Alto,Tenor,Bass"),
    show_chords: bool = Form(False),
    chords_json: str = Form("[]"),
    accompaniment_style: str = Form("none"),
    show_accompaniment: bool = Form(True),
):
    s = converter.parse(xml_data)
    if not isinstance(s, stream.Score):
        wrapper = stream.Score()
        wrapper.insert(0, s)
        s = wrapper

    orig_mode = s.analyze("key").mode
    first_ks = s.recurse().getElementsByClass(key.KeySignature).first()
    if first_ks is not None:
        current_sharps = first_ks.sharps
    else:
        current_sharps = s.analyze("key").sharps

    if semitones != 0:
        FIFTHS_DELTA = {
            0: 0, 1: -5, 2: 2, 3: -3, 4: 4, 5: -1,
            6: 6, 7: 1, 8: -4, 9: 3, 10: -2, 11: 5,
        }
        mod_semi = semitones % 12
        delta_sharps = FIFTHS_DELTA[mod_semi]

        raw_new_sharps = current_sharps + delta_sharps
        if raw_new_sharps > 6:
            new_sharps = raw_new_sharps - 12
        elif raw_new_sharps < -6:
            new_sharps = raw_new_sharps + 12
        else:
            new_sharps = raw_new_sharps

        old_tonic = key.KeySignature(current_sharps).asKey().tonic
        new_tonic = key.KeySignature(new_sharps).asKey().tonic
        iv = interval.Interval(old_tonic, new_tonic)

        while iv.semitones > semitones:
            iv = interval.Interval(iv.semitones - 12)
        while iv.semitones < semitones:
            iv = interval.Interval(iv.semitones + 12)

        if semitones == -3:
            iv = interval.Interval("m-3")
        elif semitones == 9:
            iv = interval.Interval("M6")
        elif semitones == -15:
            iv = interval.Interval("m-10")

        s = s.transpose(iv)
        current_sharps = new_sharps

        target_containers = list(s.parts) if s.parts else [s]
        for p in target_containers:
            for ks in list(p.recurse().getElementsByClass(key.KeySignature)):
                if ks.activeSite is not None:
                    ks.activeSite.remove(ks)
            first_m = p.recurse().getElementsByClass(stream.Measure).first()
            if first_m is not None:
                first_m.insert(0, key.KeySignature(current_sharps))
            for n in p.recurse().notes:
                if isinstance(n, note.Note) and n.pitch.accidental is not None:
                    n.pitch.accidental.displayStatus = None
            p.makeAccidentals(inPlace=True)

    analyzed_key = key.KeySignature(current_sharps).asKey(orig_mode)
    tonic_pc = analyzed_key.tonic.pitchClass

    raw_chords = json.loads(chords_json) if chords_json else []
    if not raw_chords:
        final_chords = suggest_measure_chords(s, analyzed_key)
    else:
        final_chords = []
        for c_str in raw_chords:
            clean_c = c_str.strip()
            if not clean_c:
                final_chords.append("")
                continue
            if semitones != 0:
                try:
                    cs = harmony.ChordSymbol(clean_c.replace("b", "-"))
                    cs_trans = cs.transpose(iv if "iv" in locals() else semitones)
                    root_p = cs_trans.root()
                    if analyzed_key.sharps < 0 and root_p.accidental and root_p.accidental.alter > 0:
                        cs_trans = cs_trans.transpose("d2")
                    elif analyzed_key.sharps >= 0 and root_p.accidental and root_p.accidental.alter < 0:
                        cs_trans = cs_trans.transpose("A-2")
                    fig = cs_trans.figure.replace("-", "b")
                    final_chords.append(fig)
                except Exception:
                    final_chords.append(clean_c)
            else:
                final_chords.append(clean_c)

    if make_satb:
        new_score = stream.Score()
        new_score.metadata = metadata.Metadata()
        new_score.metadata.title = s.metadata.title if (s.metadata and s.metadata.title) else "SATB Vocal Quartet"
        new_score.metadata.composer = "AI Smart Score Studio"

        if s.parts:
            melody_source = max(s.parts, key=lambda p: len(list(p.recurse().notes)))
        else:
            melody_source = s

        measures = list(melody_source.recurse().getElementsByClass(stream.Measure))
        notes_in_measures = sum(len(list(m.recurse().notes)) for m in measures)
        if not measures or notes_in_measures == 0:
            rebuilt = melody_source.flatten().notesAndRests.stream().makeMeasures()
            measures = list(rebuilt.getElementsByClass(stream.Measure))

        ts_list = s.recurse().getElementsByClass("TimeSignature")
        ts_orig = ts_list[0] if ts_list else None
        expected_bar_ql = ts_orig.barDuration.quarterLength if ts_orig else 4.0

        merged_measures = []
        for m in measures:
            m_ql = sum(el.quarterLength for el in m.recurse().notesAndRests)
            if merged_measures:
                prev_m = merged_measures[-1]
                prev_ql = sum(el.quarterLength for el in prev_m.recurse().notesAndRests)
                if len(merged_measures) > 1 and prev_ql < expected_bar_ql and round(prev_ql + m_ql, 2) <= expected_bar_ql:
                    for el in list(m.recurse().notesAndRests):
                        prev_m.append(el)
                    continue
            merged_measures.append(m)
        measures = merged_measures
        if not raw_chords and len(final_chords) != len(measures):
            temp_score = stream.Score()
            temp_part = stream.Part()
            for mm in measures:
                temp_part.append(mm)
            temp_score.insert(0, temp_part)
            final_chords = suggest_measure_chords(temp_score, analyzed_key)

        sop_shift = 12 if sop_octave_up else 0
        sop_shift_offset = 0 if sop_octave_up else 12

        all_sop_midis = []
        for m in measures:
            for el in m.recurse().notes:
                mn = extract_melody_from_element(el)
                if mn is not None:
                    all_sop_midis.append(mn.pitch.transpose(sop_shift).midi)
        sop_avg_midi = (sum(all_sop_midis) / len(all_sop_midis)) if all_sop_midis else 72.0
        is_low_sop = sop_avg_midi < 67

        soprano = stream.Part(id="Soprano")
        alto = stream.Part(id="Alto")
        tenor = stream.Part(id="Tenor")
        bass = stream.Part(id="Bass")

        soprano.partName = "Soprano"
        alto.partName = "Alto"
        tenor.partName = "Tenor"
        bass.partName = "Bass"

        prev_a = None
        prev_t = None
        prev_b = None
        note_triads_log: List[List[str]] = []

        total_measures = len(measures)

        def build_triad_from_degree(r_deg: int) -> List[str]:
            r = analyzed_key.pitchFromDegree(r_deg)
            t = analyzed_key.pitchFromDegree(((r_deg + 1) % 7) + 1)
            f = analyzed_key.pitchFromDegree(((r_deg + 3) % 7) + 1)
            return [r.name, t.name, f.name]

        half_bar_ql = (expected_bar_ql / 2.0) if expected_bar_ql > 0 else 2.0

        def choose_half_bar_triad(anchor_pitch: pitch.Pitch, default_triad: List[str], is_final: bool) -> List[str]:
            if is_final:
                return build_triad_from_degree(1)
            if anchor_pitch.name in default_triad:
                return default_triad
            deg = analyzed_key.getScaleDegreeFromPitch(anchor_pitch)
            # 멜로디 음이 3화음의 3음이나 근음이 되도록 자연스러운 다이아토닉 화음 배정
            mapping = {1: 6, 2: 5, 3: 1, 4: 4, 5: 1, 6: 4, 7: 5}
            return build_triad_from_degree(mapping.get(deg, 1))

        for idx, m in enumerate(measures):
            m_num = idx + 1
            m_s = stream.Measure(number=m_num)
            m_a = stream.Measure(number=m_num)
            m_t = stream.Measure(number=m_num)
            m_b = stream.Measure(number=m_num)

            if idx == 0:
                m_s.insert(0, clef.TrebleClef())
                m_a.insert(0, clef.TrebleClef())
                m_t.insert(0, clef.BassClef())
                m_b.insert(0, clef.BassClef())

                for target_m in [m_s, m_a, m_t, m_b]:
                    target_m.append(key.KeySignature(current_sharps))
                    if ts_orig:
                        target_m.append(ts_orig)

            m_chord_str = final_chords[idx] if idx < len(final_chords) and final_chords[idx] else ""
            base_triad = []
            if m_chord_str:
                try:
                    cs_obj = harmony.ChordSymbol(m_chord_str.replace("b", "-"))
                    if cs_obj.pitches:
                        base_triad = [p.name for p in cs_obj.pitches[:3]]
                except Exception:
                    base_triad = []
            if len(base_triad) < 3:
                base_triad = build_triad_from_degree(1)

            is_last_measure = idx == total_measures - 1
            raw_elements = list(m.recurse().notesAndRests)

            first_half_anchor = None
            second_half_anchor = None
            scan_beat = 0.0
            for el in raw_elements:
                mn = extract_melody_from_element(el)
                if mn is not None:
                    p_shifted = mn.pitch.transpose(sop_shift)
                    if scan_beat < half_bar_ql and first_half_anchor is None:
                        first_half_anchor = p_shifted
                    elif scan_beat >= half_bar_ql and second_half_anchor is None:
                        second_half_anchor = p_shifted
                scan_beat += el.quarterLength

            triad_first_half = (
                choose_half_bar_triad(first_half_anchor, base_triad, is_last_measure and second_half_anchor is None)
                if first_half_anchor is not None
                else base_triad
            )
            triad_second_half = (
                choose_half_bar_triad(second_half_anchor, triad_first_half, is_last_measure)
                if second_half_anchor is not None
                else triad_first_half
            )

            cur_beat = 0.0
            for n_idx, el in enumerate(raw_elements):
                mel_note = extract_melody_from_element(el)
                q_len = el.quarterLength

                if mel_note is not None:
                    s_pitch = mel_note.pitch.transpose(sop_shift)
                    n_s = note.Note(s_pitch, quarterLength=q_len)
                    if mel_note.tie is not None:
                        n_s.tie = tie.Tie(mel_note.tie.type)

                    is_final_note = is_last_measure and (n_idx == len(raw_elements) - 1)
                    is_tied_cont = mel_note.tie is not None and mel_note.tie.type in ("continue", "stop")

                    active_triad = triad_first_half if cur_beat < half_bar_ql else triad_second_half
                    if is_final_note:
                        active_triad = build_triad_from_degree(1)
                    note_triads_log.append(active_triad)

                    if is_tied_cont and prev_a is not None and prev_t is not None and prev_b is not None:
                        a_pitch = pitch.Pitch(midi=prev_a)
                        t_pitch = pitch.Pitch(midi=prev_t)
                        b_pitch = pitch.Pitch(midi=prev_b)
                    else:
                        root_name, third_name, fifth_name = active_triad[0], active_triad[1], active_triad[2]

                        is_weak_eighth = (q_len <= 0.5) and (round(cur_beat % 1.5, 2) != 0.0) and (round(cur_beat % 1.0, 2) != 0.0)
                        if is_weak_eighth and prev_b is not None:
                            b_pitch = pitch.Pitch(midi=prev_b)
                        else:
                            target_b = (tonic_pc + 48 - sop_shift_offset) if is_final_note else (prev_b or (42 if is_low_sop else 48))
                            b_min_limit = 35 if is_low_sop else 43
                            b_max_limit = 52 if is_low_sop else 58
                            b_pitch = find_closest_pitch(root_name, b_min_limit, b_max_limit, target_b)

                        rem_names = [name for name in active_triad if name != s_pitch.name]
                        if not rem_names:
                            rem_names = [third_name, fifth_name]

                        a_candidates = []
                        for name in rem_names:
                            for octv in range(3, 6):
                                cand = pitch.Pitch(f"{name}{octv}")
                                if 3 <= (s_pitch.midi - cand.midi) <= 9:
                                    a_candidates.append(cand)

                        if a_candidates:
                            if prev_a is not None:
                                a_pitch = min(a_candidates, key=lambda x: abs(x.midi - prev_a))
                            else:
                                a_pitch = min(a_candidates, key=lambda x: abs((s_pitch.midi - x.midi) - 5))
                        else:
                            a_pitch = find_closest_pitch(rem_names[0], 45, s_pitch.midi - 3, s_pitch.midi - 5)

                        tenor_name = rem_names[1] if (len(rem_names) > 1 and rem_names[0] == a_pitch.name) else rem_names[0]
                        if tenor_name == a_pitch.name and root_name != a_pitch.name:
                            tenor_name = root_name

                        t_min = max(40 if is_low_sop else 46, b_pitch.midi + 4)
                        t_max = max(t_min, min(58 if is_low_sop else 62, a_pitch.midi - 3))
                        ideal_t = prev_t if prev_t is not None else ((a_pitch.midi + b_pitch.midi) // 2)
                        t_pitch = find_closest_pitch(tenor_name, t_min, t_max, ideal_t)

                    prev_a, prev_t, prev_b = a_pitch.midi, t_pitch.midi, b_pitch.midi

                    n_a = note.Note(a_pitch, quarterLength=q_len)
                    n_t = note.Note(t_pitch, quarterLength=q_len)
                    n_b = note.Note(b_pitch, quarterLength=q_len)
                    if mel_note.tie is not None:
                        n_a.tie = tie.Tie(mel_note.tie.type)
                        n_t.tie = tie.Tie(mel_note.tie.type)
                        n_b.tie = tie.Tie(mel_note.tie.type)

                    m_s.append(n_s)
                    m_a.append(n_a)
                    m_t.append(n_t)
                    m_b.append(n_b)
                elif isinstance(el, note.Rest):
                    for target_m in [m_s, m_a, m_t, m_b]:
                        target_m.append(note.Rest(quarterLength=q_len))

                cur_beat += q_len

            if idx == 0:
                bar_ql = sum(el.quarterLength for el in m_s.notesAndRests)
                if 0 < bar_ql < expected_bar_ql:
                    for target_m in (m_s, m_a, m_t, m_b):
                        target_m.padAsAnacrusis()

            soprano.append(m_s)
            alto.append(m_a)
            tenor.append(m_t)
            bass.append(m_b)

        review_and_refine_satb(soprano, alto, tenor, bass, note_triads_log, analyzed_key, sop_avg_midi)

        selected_list = [p.strip() for p in active_parts.split(",") if p.strip()]
        part_map = {
            "Soprano": soprano,
            "Alto": alto,
            "Tenor": tenor,
            "Bass": bass,
        }
        chosen_parts = [part_map[name] for name in ["Soprano", "Alto", "Tenor", "Bass"] if name in selected_list]
        if not chosen_parts:
            chosen_parts = [soprano]

        for part in chosen_parts:
            for n in part.recurse().notes:
                if isinstance(n, note.Note) and n.pitch.accidental is not None:
                    n.pitch.accidental.displayStatus = None
            part.makeAccidentals(inPlace=True)
            new_score.insert(0, part)
        s = new_score

    top_part = s.parts[0] if s.parts else s
    for idx, m in enumerate(top_part.recurse().getElementsByClass(stream.Measure)):
        for existing_cs in list(m.getElementsByClass(harmony.ChordSymbol)):
            m.remove(existing_cs)
        if show_chords and idx < len(final_chords) and final_chords[idx]:
            try:
                cs_obj = harmony.ChordSymbol(final_chords[idx].replace("b", "-"))
                m.insert(0, cs_obj)
            except Exception:
                pass

    for n in s.recurse().notes:
        if isinstance(n, note.Note):
            n.lyrics = []
            if solfege_mode == "fixed":
                n.lyric = SOLFEGE_KO[n.pitch.pitchClass]
            elif solfege_mode == "movable":
                diff = (n.pitch.pitchClass - tonic_pc) % 12
                n.lyric = SOLFEGE_KO[diff]

    if accompaniment_style in ("arpeggio", "chord"):
        ref_part = s.parts[0] if s.parts else s
        ref_measures = list(ref_part.recurse().getElementsByClass(stream.Measure))
        ts_list = s.recurse().getElementsByClass("TimeSignature")
        ts_orig = ts_list[0] if ts_list else None

        piano_rh, piano_lh = build_piano_accompaniment_parts(
            ref_measures, final_chords, analyzed_key, current_sharps, ts_orig, accompaniment_style
        )

        audio_score = stream.Score()
        audio_score.metadata = s.metadata
        for p in (list(s.parts) if s.parts else [s]):
            audio_score.insert(0, p)
        audio_score.insert(0, piano_rh)
        audio_score.insert(0, piano_lh)

        audio_xml = score_to_xml_string(audio_score, measures_per_line=4)

        if show_accompaniment:
            display_xml = audio_xml
        else:
            display_xml = score_to_xml_string(s, measures_per_line=4)
    else:
        display_xml = score_to_xml_string(s, measures_per_line=4)
        audio_xml = display_xml

    def preserve_barlines_from_source(target_xml: str, source_xml: str) -> str:
        import copy
        import xml.etree.ElementTree as ET
        try:
            src_root = ET.fromstring(source_xml)
            tgt_root = ET.fromstring(target_xml)
            src_part = next((el for el in src_root.iter() if el.tag.split("}")[-1] == "part"), None)
            if src_part is None:
                return target_xml

            # 원본 XML 마디 인덱스(0-based)별 repeat/ending이 포함된 barline 수집
            src_barlines = {}
            src_measures = [m for m in list(src_part) if m.tag.split("}")[-1] == "measure"]
            for idx, m in enumerate(src_measures):
                bls = []
                for child in list(m):
                    if child.tag.split("}")[-1] == "barline":
                        has_rep_or_end = any(
                            sub.tag.split("}")[-1] in ("repeat", "ending") for sub in child.iter()
                        )
                        if has_rep_or_end:
                            bls.append(copy.deepcopy(child))
                if bls:
                    src_barlines[idx] = bls

            if not src_barlines:
                return target_xml

            tgt_parts = [el for el in tgt_root.iter() if el.tag.split("}")[-1] == "part"]
            for p_idx, part in enumerate(tgt_parts):
                tgt_measures = [m for m in list(part) if m.tag.split("}")[-1] == "measure"]
                for m_idx, bls in src_barlines.items():
                    if m_idx >= len(tgt_measures):
                        continue
                    tm = tgt_measures[m_idx]
                    # 기존 중복 barline 제거 후 원본 barline 복원
                    for old_bl in [c for c in list(tm) if c.tag.split("}")[-1] == "barline"]:
                        tm.remove(old_bl)
                    for bl in bls:
                        bl_copy = copy.deepcopy(bl)
                        # 1·2번 볼타 괄호(ending)는 맨 위 파트(Soprano)에만 표시하고, 도돌이표(repeat)는 모든 파트에 유지
                        if p_idx > 0:
                            for sub in list(bl_copy):
                                if sub.tag.split("}")[-1] == "ending":
                                    bl_copy.remove(sub)
                        if len(list(bl_copy)) > 0:
                            if bl_copy.get("location") == "left":
                                tm.insert(0, bl_copy)
                            else:
                                tm.append(bl_copy)

            return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(tgt_root, encoding="unicode")
        except Exception:
            return target_xml

    display_xml = preserve_barlines_from_source(display_xml, xml_data)
    audio_xml = preserve_barlines_from_source(audio_xml, xml_data)

    return {
        "xml": display_xml,
        "audio_xml": audio_xml,
        "key": f"{analyzed_key.tonic.name} {analyzed_key.mode}",
        "chords": final_chords,
    }


@app.post("/api/export/midi")
async def export_midi(xml_data: str = Form(...), bpm: int = Form(100)):
    try:
        s = converter.parse(xml_data)
        for mm in list(s.recurse().getElementsByClass(tempo.MetronomeMark)):
            if mm.activeSite is not None:
                mm.activeSite.remove(mm)

        mark = tempo.MetronomeMark(number=max(20, min(300, bpm)))
        s.insert(0, mark)
        for p in s.parts:
            p.insert(0, tempo.MetronomeMark(number=max(20, min(300, bpm))))

        with tempfile.TemporaryDirectory() as tmpdir:
            midi_path = os.path.join(tmpdir, "exported_score.mid")
            s.write("midi", fp=midi_path)
            with open(midi_path, "rb") as f:
                midi_bytes = f.read()
        return Response(
            content=midi_bytes,
            media_type="audio/midi",
            headers={"Content-Disposition": f'attachment; filename="smart_score_{bpm}bpm.mid"'},
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"MIDI 변환 오류: {str(e)}")


import uuid
import threading

OMR_JOBS: dict = {}

def _run_upload_job(job_id: str, filename: str, content: bytes):
    import asyncio
    from starlette.datastructures import UploadFile as StarletteUploadFile
    import io
    try:
        OMR_JOBS[job_id]["status"] = "processing"
        fake_file = StarletteUploadFile(filename=filename, file=io.BytesIO(content))
        res = asyncio.run(upload_score(fake_file))
        OMR_JOBS[job_id] = {"status": "done", "result": res}
    except HTTPException as he:
        OMR_JOBS[job_id] = {"status": "error", "detail": he.detail}
    except Exception as e:
        OMR_JOBS[job_id] = {"status": "error", "detail": f"악보 변환 오류: {str(e)}"}

@app.post("/api/upload/async")
async def upload_score_async(file: UploadFile = File(...)):
    filename = file.filename or "uploaded_score"
    content = await file.read()
    job_id = uuid.uuid4().hex
    OMR_JOBS[job_id] = {"status": "queued"}
    t = threading.Thread(target=_run_upload_job, args=(job_id, filename, content), daemon=True)
    t.start()
    return {"job_id": job_id}

@app.get("/api/jobs/{job_id}")
async def get_upload_job(job_id: str):
    job = OMR_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
    if job["status"] == "done":
        data = job["result"]
        OMR_JOBS.pop(job_id, None)
        return {"status": "done", **data}
    if job["status"] == "error":
        detail = job.get("detail", "변환 실패")
        OMR_JOBS.pop(job_id, None)
        return {"status": "error", "detail": detail}
    return {"status": job["status"]}

@app.get("/health")
def health_check():
    return {"status": "ok"}
