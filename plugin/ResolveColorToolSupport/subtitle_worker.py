#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rule-based subtitle cleanup and optional script comparison.

Runs as a separate ResolvePython process. It never changes the timeline;
it reads the current timeline's subtitle track and writes a normalized SRT
plus CSV reports.
"""
import csv
import datetime
import difflib
import json
import math
import os
import re
import sys
import time
import traceback

MIN_DURATION = 5.0 / 6.0
MAX_DURATION = 7.0
CPS_LIMIT = 20.0
MAX_LINE_CHARS = 42
TARGET_LINE_CHARS = 32
BOLD_TAG_RE = re.compile(r"</?b(?:\s[^>]*)?>", re.IGNORECASE)
ANY_TAG_RE = re.compile(r"<[^>]+>")
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)?(?:-[A-Za-z0-9]+)*")
ABBREV_RE = re.compile(
    r"\b(Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|Mt|Ft|vs|etc|Inc|Ltd|Co|Corp|No|Fig|Dept|Est|approx)\.",
    re.IGNORECASE,
)
INITIALS_RE = re.compile(r"\b([A-Za-z])\.(?=\s*[A-Z]\.)")
ACRONYM_DOT_RE = re.compile(r"\b(?:[A-Za-z]\.){2,}")
ACRONYM_FINAL_RE = re.compile(r"\b(?:[A-Za-z]\.)+[A-Za-z]\b")
SENTENCE_BREAK_RE = re.compile(
    r'([.!?…]+[\"\'”’)\]]*)\s+(?=[\"\'“‘(\[]?[A-Z0-9])'
)
TERMINAL_PUNCT_RE = re.compile(r'[.!?…,;:—–\-][\"\'”’)\]]*$')
DETERMINERS = {
    "a", "an", "the", "my", "your", "his", "her", "its", "our", "their",
    "this", "that", "these", "those", "some", "any", "no", "every", "each",
    "another", "either", "neither",
}
SUBJECT_PRONOUNS = {"i", "you", "he", "she", "it", "we", "they", "there"}
CONJUNCTIONS = {
    "and", "but", "or", "so", "because", "if", "when", "while", "though",
    "although", "unless", "until", "since", "that", "which", "who", "whom",
    "whose", "where", "whether", "before", "after",
}
PREPOSITIONS = {
    "of", "to", "in", "for", "with", "on", "at", "by", "from", "about",
    "into", "over", "under", "between", "through", "during", "without",
    "within", "across", "against", "toward", "towards", "upon",
}
ISSUE_LABELS = {
    "sentence_split": "两句合并",
    "script_boundary_split": "按剧本拆句",
    "sentence_split_estimated": "拆分切点待复核",
    "long_sentence_split": "长句拆分",
    "long_sentence_split_estimated": "长句切点待复核",
    "duration_short": "时长过短",
    "duration_long": "时长过长",
    "cps_high": "CPS 超限",
    "line_too_long": "单行超长",
    "too_many_lines": "超过两行",
    "missing_end_punctuation": "句末缺标点",
    "bold_removed": "已清理加粗标签",
    "script_replace": "剧本文字差异",
    "script_extra": "成片多出",
    "script_missing": "成片缺失",
    "script_issue": "剧本对稿",
}


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    last_error = None
    for _ in range(30):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.05)
    raise last_error


def fmt_srt_time(seconds):
    total = max(0, int(round(seconds * 1000)))
    hours, total = divmod(total, 3600000)
    minutes, total = divmod(total, 60000)
    secs, millis = divmod(total, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def safe_name(name):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip(" .")
    return cleaned or "timeline"


def clean_srt_text(text):
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u2028", "\n").replace("\u2029", "\n")
    text = BOLD_TAG_RE.sub("", text)
    return text.strip()


def plain_text(text):
    lines = []
    for line in clean_srt_text(text).splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def split_sentences(text):
    text = plain_text(text)
    if not text:
        return []
    protected = ACRONYM_DOT_RE.sub(lambda m: m.group(0).replace(".", "\uE000"), text)
    protected = ACRONYM_FINAL_RE.sub(lambda m: m.group(0).replace(".", "\uE000"), protected)
    protected = ABBREV_RE.sub(lambda m: m.group(1) + "\uE000", protected)
    protected = INITIALS_RE.sub(lambda m: m.group(1) + "\uE000", protected)
    protected = re.sub(r"(?<=\d)\.(?=\d)", "\uE000", protected)
    parts = []
    last = 0
    for match in SENTENCE_BREAK_RE.finditer(protected):
        parts.append(protected[last:match.end(1)])
        last = match.end()
    parts.append(protected[last:])
    sentences = []
    for part in parts:
        part = part.replace("\uE000", ".").strip()
        part = re.sub(r"[ \t]+", " ", part)
        if part:
            sentences.append(part)
    return sentences


def word_list(text):
    result = []
    for word in WORD_RE.findall(text or ""):
        norm = word.replace("’", "'").lower()
        result.append((norm, word))
    return result


def wrap_text(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return [""]
    if len(text) <= TARGET_LINE_CHARS:
        return [text]
    words = text.split()
    if len(words) < 2:
        return [text]
    candidates = []
    for index in range(1, len(words)):
        first = " ".join(words[:index])
        second = " ".join(words[index:])
        if len(first) > MAX_LINE_CHARS or len(second) > MAX_LINE_CHARS:
            continue
        last_word = re.sub(r"[^A-Za-z0-9']", "", words[index - 1]).lower()
        next_word = re.sub(r"[^A-Za-z0-9']", "", words[index]).lower()
        score = abs(len(first) - len(second))
        if first.rstrip().endswith((",", ";", ":", "—", "-")):
            score -= 10
        if next_word in CONJUNCTIONS:
            score -= 8
        if next_word in PREPOSITIONS:
            score -= 5
        if last_word in DETERMINERS:
            score += 30
        if last_word in SUBJECT_PRONOUNS:
            score += 18
        if len(second) < max(8, 0.4 * len(first)):
            score += 8
        if len(first) < max(8, 0.4 * len(second)):
            score += 6
        if index > 1 and words[index - 1][:1].isupper() and words[index][:1].isupper():
            score += 20
        candidates.append((score, index, first, second))
    if not candidates:
        return [text]
    _, _, first, second = min(candidates, key=lambda row: (row[0], abs(len(row[2]) - len(row[3]))))
    return [first, second]


def chunk_text(text, limit=MAX_LINE_CHARS * 2):
    words = (text or "").split()
    if not words:
        return []
    chunks = []
    current = []
    while words:
        word = words[0]
        if current and len(" ".join(current + [word])) > limit:
            cut = len(current)
            for index in range(len(current) - 1, max(0, len(current) - 8), -1):
                boundary = re.sub(r"[^A-Za-z0-9']", "", current[index]).lower()
                if current[index - 1].rstrip().endswith((",", ";", ":")) or boundary in CONJUNCTIONS or boundary in PREPOSITIONS:
                    cut = index
                    break
            if cut <= 0:
                cut = len(current)
            chunks.append(" ".join(current[:cut]))
            current = current[cut:]
            continue
        current.append(word)
        words.pop(0)
    if current:
        chunks.append(" ".join(current))
    for chunk in chunks:
        if len(chunk) > limit:
            return [text]
    return chunks


def parse_script_file(path):
    ext = os.path.splitext(path)[1].lower()
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        raw = handle.read()
    blocks = []
    if ext in (".srt", ".vtt"):
        current = []
        for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            stripped = line.strip()
            if not stripped:
                if current:
                    blocks.append(" ".join(current))
                    current = []
                continue
            if "-->" in stripped:
                continue
            if re.fullmatch(r"\d+", stripped):
                continue
            if stripped.upper().startswith("WEBVTT") or stripped.upper().startswith(("NOTE ", "STYLE ", "REGION ")):
                continue
            current.append(ANY_TAG_RE.sub("", stripped))
        if current:
            blocks.append(" ".join(current))
    else:
        for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            line = ANY_TAG_RE.sub("", line).strip()
            if line:
                blocks.append(line)
    sentences = []
    for block in blocks:
        cleaned = plain_text(block)
        if not cleaned:
            continue
        sentences.extend(split_sentences(cleaned))
    return sentences


def script_boundary_positions(original, script_sentences):
    """Find character offsets inside ASR cues where the next script sentence starts."""
    cue_texts = []
    flat_tokens = []
    for cue_index, row in enumerate(original):
        flat = plain_text(clean_srt_text(row["raw"]))
        cue_texts.append(flat)
        for match in WORD_RE.finditer(flat):
            flat_tokens.append([
                match.group(0).replace("’", "'").lower(), cue_index,
                match.start(), match.end(),
            ])
    script_tokens = []
    for sentence_index, sentence in enumerate(script_sentences):
        for word in WORD_RE.findall(sentence):
            script_tokens.append((word.replace("’", "'").lower(), sentence_index))
    if not flat_tokens or not script_tokens:
        return {}
    matcher = difflib.SequenceMatcher(
        None, [row[0] for row in flat_tokens], [row[0] for row in script_tokens],
        autojunk=False,
    )
    mapping = {}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                mapping[i1 + offset] = j1 + offset
    boundaries = {}
    for index in range(len(flat_tokens) - 1):
        if index not in mapping or index + 1 not in mapping:
            continue
        current_sentence = script_tokens[mapping[index]][1]
        next_sentence = script_tokens[mapping[index + 1]][1]
        if next_sentence != current_sentence + 1:
            continue
        cue_index = flat_tokens[index][1]
        next_cue = flat_tokens[index + 1][1]
        if cue_index != next_cue:
            continue
        position = flat_tokens[index + 1][2]
        if 0 < position < len(cue_texts[cue_index]):
            boundaries.setdefault(cue_index, set()).add(position)
    return boundaries


def issue(kind, timecode, detail, context=""):
    return {
        "kind": kind,
        "label": ISSUE_LABELS.get(kind, kind),
        "timecode": timecode,
        "detail": detail,
        "context": context,
    }


def compare_script(work, fps, script_path):
    script_sentences = parse_script_file(script_path)
    if not script_sentences:
        raise RuntimeError("剧本文件中没有读到可用台词：" + script_path)
    asr_tokens = []
    token_map = []
    for cue_index, cue in enumerate(work):
        for norm, raw in word_list(cue["text"]):
            asr_tokens.append((norm, raw, cue_index))
    script_tokens = []
    for sentence_index, sentence in enumerate(script_sentences):
        for norm, raw in word_list(sentence):
            script_tokens.append((norm, raw, sentence_index))
    if not asr_tokens or not script_tokens:
        return [], {"scriptSentences": len(script_sentences), "matchedWords": 0,
                    "scriptWords": len(script_tokens), "asrWords": len(asr_tokens)}
    asr_norm = [row[0] for row in asr_tokens]
    script_norm = [row[0] for row in script_tokens]
    matcher = difflib.SequenceMatcher(None, asr_norm, script_norm, autojunk=False)
    issues = []
    matched = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            matched += i2 - i1
            continue
        if tag == "replace":
            kind = "script_replace"
            asr_text = " ".join(row[1] for row in asr_tokens[i1:i2])
            script_text = " ".join(row[1] for row in script_tokens[j1:j2])
            detail = "识别：%s ｜ 剧本：%s" % (asr_text, script_text)
            anchor_index = min(i1, len(asr_tokens) - 1)
        elif tag == "delete":
            kind = "script_extra"
            asr_text = " ".join(row[1] for row in asr_tokens[i1:i2])
            detail = "成片多出：%s" % asr_text
            anchor_index = min(i1, len(asr_tokens) - 1)
        else:
            kind = "script_missing"
            script_text = " ".join(row[1] for row in script_tokens[j1:j2])
            detail = "剧本有、成片无：%s" % script_text
            anchor_index = min(i1, len(asr_tokens) - 1) if asr_tokens else None
        if anchor_index is not None:
            cue = work[asr_tokens[anchor_index][2]]
            tc = fmt_srt_time(cue["start"] / fps)
            context = cue["text"]
        else:
            tc = "00:00:00,000"
            context = ""
        issues.append(issue(kind, tc, detail, context))
    return issues, {
        "scriptSentences": len(script_sentences),
        "matchedWords": matched,
        "scriptWords": len(script_tokens),
        "asrWords": len(asr_tokens),
    }


def main():
    job_path = sys.argv[1]
    with open(job_path, "r", encoding="utf-8-sig") as handle:
        job = json.load(handle)
    result_path = job["resultFile"]
    started = now_text()
    try:
        write_json(result_path, {"state": "running", "message": "正在读取时间线…", "startedAt": started})
        import DaVinciResolveScript as dvr
        resolve = dvr.scriptapp("Resolve")
        project = resolve.GetProjectManager().GetCurrentProject()
        if not project:
            raise RuntimeError("当前没有打开的项目")
        timeline = None
        for index in range(1, int(project.GetTimelineCount() or 0) + 1):
            candidate = project.GetTimelineByIndex(index)
            if candidate and candidate.GetUniqueId() == job["timelineId"]:
                timeline = candidate
                break
        if timeline is None:
            raise RuntimeError("找不到时间线：" + str(job.get("timelineName") or job.get("timelineId")))
        fps = float(project.GetSetting("timelineFrameRate") or 24.0)
        tl_start = timeline.GetStartFrame()
        tl_end = timeline.GetEndFrame()
        timeline_frames = max(1, int(tl_end - tl_start))
        min_frames = int(math.ceil(MIN_DURATION * fps - 1e-7))
        max_frames = int(math.floor(MAX_DURATION * fps + 1e-7))
        original = []
        track_count = int(timeline.GetTrackCount("subtitle") or 0)
        for track_index in range(1, track_count + 1):
            items = timeline.GetItemListInTrack("subtitle", track_index) or []
            if not items:
                continue
            for item in items:
                raw = item.GetName() or ""
                start = int(item.GetStart()) - tl_start
                end = int(item.GetEnd()) - tl_start
                original.append({"start": start, "end": end, "raw": raw})
            break
        original.sort(key=lambda row: (row["start"], row["end"]))
        script_sentences = []
        forced_boundaries = {}
        if job.get("scriptPath"):
            script_sentences = parse_script_file(job["scriptPath"])
            if not script_sentences:
                raise RuntimeError("剧本文件中没有读到可用台词：" + job["scriptPath"])
            forced_boundaries = script_boundary_positions(original, script_sentences)

        work = []
        for source_index, row in enumerate(original):
            raw = row["raw"]
            bold_removed = bool(BOLD_TAG_RE.search(raw))
            text = clean_srt_text(raw)
            flat = plain_text(text)
            if not flat:
                continue
            cut_points = sorted(forced_boundaries.get(source_index) or [])
            script_split_applied = bool(cut_points)
            if cut_points:
                sentences = []
                cursor = 0
                for cut_point in cut_points + [len(flat)]:
                    piece = flat[cursor:cut_point].strip()
                    cursor = cut_point
                    if piece:
                        parts = split_sentences(piece)
                        sentences.extend(parts or [piece])
            else:
                sentences = split_sentences(flat)
            if not sentences:
                sentences = [flat]
            chunks = []
            chunk_flags = []
            for sentence in sentences:
                pieces = chunk_text(sentence)
                if not pieces:
                    pieces = [sentence]
                if len(pieces) > 1:
                    chunk_flags.append("long_sentence_split")
                chunks.extend(pieces)
            total_chars = max(1, sum(len(item) for item in chunks))
            duration = max(0, row["end"] - row["start"])
            if len(chunks) == 1:
                bounds = [(row["start"], row["end"])]
            else:
                bounds = []
                cursor = row["start"]
                accumulated = 0
                for chunk_index, chunk in enumerate(chunks):
                    accumulated += len(chunk)
                    if chunk_index == len(chunks) - 1:
                        chunk_end = row["end"]
                    else:
                        chunk_end = row["start"] + int(round(duration * accumulated / float(total_chars)))
                        if chunk_end <= cursor:
                            chunk_end = cursor + 1
                        if chunk_end > row["end"]:
                            chunk_end = row["end"]
                    bounds.append((cursor, max(cursor, chunk_end)))
                    cursor = chunk_end
            for chunk_index, (chunk, (start, end)) in enumerate(zip(chunks, bounds)):
                flags = []
                if len(sentences) > 1 and chunk_index == 0:
                    flags.append("script_boundary_split" if script_split_applied else "sentence_split")
                    flags.append("sentence_split_estimated")
                if chunk_flags and chunk_index == 0:
                    flags.append("long_sentence_split")
                    flags.append("long_sentence_split_estimated")
                if bold_removed and chunk_index == 0:
                    flags.append("bold_removed")
                work.append({
                    "start": max(0, min(start, timeline_frames)),
                    "end": max(0, min(end, timeline_frames)),
                    "text": chunk,
                    "source_index": source_index,
                    "orig_text": flat,
                    "flags": flags,
                })

        # Resolve display duration and CPS, using empty gaps without overlapping.
        for index, cue in enumerate(work):
            start = int(cue["start"])
            end = int(cue["end"])
            if end <= start:
                end = start + 1
            next_start = work[index + 1]["start"] if index + 1 < len(work) else timeline_frames
            prev_end = work[index - 1]["end"] if index > 0 else 0
            next_start = min(timeline_frames, max(start, next_start))
            prev_end = max(0, min(start, prev_end))

            def duration_frames():
                return end - start

            def char_count():
                return len(cue["text"].replace("\n", " "))

            if duration_frames() < min_frames:
                target = start + min_frames
                end = min(next_start, target)
                if duration_frames() < min_frames:
                    start = max(prev_end, end - min_frames)
                    end = min(next_start, start + min_frames)
            cps = char_count() / (max(1, duration_frames()) / fps) if fps else 0.0
            if cps > CPS_LIMIT:
                need_frames = int(math.ceil(char_count() * fps / CPS_LIMIT - 1e-7))
                max_end = min(next_start, start + max_frames)
                end = max(end, min(max_end, start + need_frames))
            cps = char_count() / (max(1, duration_frames()) / fps) if fps else 0.0
            if cps > CPS_LIMIT:
                need_frames = int(math.ceil(char_count() * fps / CPS_LIMIT - 1e-7))
                min_start = max(prev_end, end - max_frames)
                start = min(start, max(min_start, end - need_frames))
            cue["start"], cue["end"] = start, end
            cps = char_count() / (max(1, duration_frames()) / fps) if fps else 0.0
            if duration_frames() < min_frames:
                cue["flags"].append("duration_short")
            if duration_frames() > max_frames:
                cue["flags"].append("duration_long")
            if cps > CPS_LIMIT + 1e-6:
                cue["flags"].append("cps_high")
            if not TERMINAL_PUNCT_RE.search(cue["text"]):
                cue["flags"].append("missing_end_punctuation")
            lines = wrap_text(cue["text"])
            cue["lines"] = lines
            if len(lines) > 2:
                cue["flags"].append("too_many_lines")
                lines = lines[:2]
                cue["lines"] = lines
            if any(len(line) > MAX_LINE_CHARS for line in lines):
                cue["flags"].append("line_too_long")
            cue["cps"] = round(cps, 1)
            cue["duration_s"] = round(duration_frames() / fps, 2)

        issues = []
        for cue in work:
            tc = fmt_srt_time(cue["start"] / fps)
            for kind in cue["flags"]:
                detail = ""
                if kind == "sentence_split":
                    detail = "检测到一条字幕包含多句，已按句末标点拆条"
                elif kind == "script_boundary_split":
                    detail = "按剧本句界把一条字幕拆开（识别文本本身可能没有句号）"
                elif kind == "sentence_split_estimated":
                    detail = "拆分切点按字符量估算，需用试听确认"
                elif kind == "long_sentence_split":
                    detail = "单句超过两行容量，已按词边界拆成多条"
                elif kind == "long_sentence_split_estimated":
                    detail = "长句拆分切点按字符量估算，需确认"
                elif kind == "duration_short":
                    detail = "无法延长到最短 %.2f 秒（%d 帧）" % (MIN_DURATION, min_frames)
                elif kind == "duration_long":
                    detail = "超过最长 %.2f 秒，仍需拆条" % MAX_DURATION
                elif kind == "cps_high":
                    detail = "CPS %.1f（上限 %.0f）" % (cue["cps"], CPS_LIMIT)
                elif kind == "line_too_long":
                    detail = "单行超过 %d 字符" % MAX_LINE_CHARS
                elif kind == "too_many_lines":
                    detail = "超过 2 行"
                elif kind == "missing_end_punctuation":
                    detail = "句末没有标点，需人工确认"
                elif kind == "bold_removed":
                    detail = "已移除文本中的 <b>/</b> 标签（不修改时间线）"
                if detail:
                    issues.append(issue(kind, tc, detail, cue["text"]))

        script_stats = None
        if job.get("scriptPath"):
            write_json(result_path, {"state": "running", "message": "正在对稿…", "startedAt": started})
            script_issues, script_stats = compare_script(work, fps, job["scriptPath"])
            issues.extend(script_issues)

        out_dir = job.get("outDir") or ""
        os.makedirs(out_dir, exist_ok=True)
        base = safe_name(job.get("timelineName") or timeline.GetName())
        srt_path = os.path.join(out_dir, base + ".srt")
        report_path = os.path.join(out_dir, base + "_字幕报告.csv")
        detail_path = os.path.join(out_dir, base + "_字幕明细.csv")

        blocks = []
        for index, cue in enumerate(work, 1):
            text = "\n".join(cue["lines"])
            blocks.append("%d\r\n%s --> %s\r\n%s\r\n" % (
                index, fmt_srt_time(cue["start"] / fps), fmt_srt_time(cue["end"] / fps), text,
            ))
        with open(srt_path, "w", encoding="utf-8", newline="") as handle:
            handle.write("\r\n".join(blocks) + ("\r\n" if blocks else ""))

        with open(report_path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["类型", "时间码", "说明", "上下文"])
            for row in issues:
                writer.writerow([row["label"], row["timecode"], row["detail"], row["context"]])
        with open(detail_path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["序号", "开始", "结束", "时长秒", "字符数", "CPS", "行数", "最长行", "问题", "文本"])
            for index, cue in enumerate(work, 1):
                writer.writerow([
                    index, fmt_srt_time(cue["start"] / fps), fmt_srt_time(cue["end"] / fps),
                    cue["duration_s"], len(cue["text"].replace("\n", " ")), cue["cps"],
                    len(cue["lines"]), max([len(x) for x in cue["lines"]] or [0]),
                    "、".join(ISSUE_LABELS.get(x, x) for x in cue["flags"]),
                    "\n".join(cue["lines"]),
                ])

        counts = {}
        for row in issues:
            counts[row["label"]] = counts.get(row["label"], 0) + 1
        summary = {
            "originalCues": len(original),
            "outputCues": len(work),
            "issueCount": len(issues),
            "counts": counts,
            "script": script_stats,
            "timeline": timeline.GetName(),
            "fps": fps,
        }
        write_json(result_path, {
            "state": "done",
            "message": "已生成规范 SRT 和报告",
            "startedAt": started,
            "finishedAt": now_text(),
            "summary": summary,
            "issues": issues[:500],
            "issueTotal": len(issues),
            "srtPath": srt_path,
            "reportPath": report_path,
            "detailPath": detail_path,
            "scriptPath": job.get("scriptPath") or "",
        })
    except Exception as exc:
        write_json(result_path, {
            "state": "failed",
            "message": str(exc),
            "startedAt": started,
            "finishedAt": now_text(),
            "traceback": traceback.format_exc(),
        })


if __name__ == "__main__":
    main()
