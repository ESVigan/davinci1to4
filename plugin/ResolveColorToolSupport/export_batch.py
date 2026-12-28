#!/usr/bin/env python3
"""Batch-export the three delivery versions + SRT for selected timelines.

Runs in its own ResolvePython process started by the color-panel Host.
Progress is written to the job JSON file so the panel can show it and cancel.
"""
import datetime
import json
import os
import re
import sys
import time

VARIANTS = {
    "full": "有字幕有音乐",
    "noSub": "无字幕有音乐",
    "noMusic": "无字幕无音乐",
    "srt": "单独字幕",
}
VARIANT_DIRS = {
    "full": "有字幕有音乐",
    "noSub": "无字幕有音乐",
    "noMusic": "无字幕无音乐",
    "srt": "字幕",
}


class CancelRequested(Exception):
    pass


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read_json(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    # The panel polls this file for live progress. Windows can briefly refuse
    # the atomic replace while the reader still has the destination open.
    last_error = None
    for attempt in range(30):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.05)
    raise last_error


def save_job(path, job):
    job["updatedAt"] = now_text()
    write_json(path, job)


def safe_name(name):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip(" .")
    return cleaned or "episode"


def connect():
    import DaVinciResolveScript as dvr

    resolve = dvr.scriptapp("Resolve")
    if resolve is None:
        raise RuntimeError("连不上 DaVinci Resolve（需要 Studio 正在运行且外部脚本设置为本地）")
    manager = resolve.GetProjectManager()
    project = manager.GetCurrentProject()
    if project is None:
        raise RuntimeError("当前没有打开的项目")
    return resolve, manager, project


def collect_music_items(timeline, music_color):
    """Every timeline item whose Clip Color equals the 音乐 label's color."""
    found = []
    for track_type in ("audio",):
        count = int(timeline.GetTrackCount(track_type) or 0)
        for track_index in range(1, count + 1):
            for item in timeline.GetItemListInTrack(track_type, track_index) or []:
                try:
                    color = item.GetClipColor() or ""
                except Exception:
                    color = ""
                if color == music_color:
                    found.append(item)
    return found


def set_music_enabled(timeline, targets, enabled=None):
    """Set every music-colored item to the requested state and verify it.

    Rendering must never depend on state left by an earlier variant or an
    interrupted export. A disabled music clip on entry used to make the
    "with music" versions silent, because only the no-music variant toggled
    clips. Set the state explicitly before every render and read it back.
    """
    if not targets:
        return 0

    pending = set(targets)
    last_error = ""
    for attempt in range(8):
        seen = set()
        for kind in ("audio",):
            try:
                track_count = int(timeline.GetTrackCount(kind) or 0)
            except Exception:
                track_count = 0
            for track_index in range(1, track_count + 1):
                try:
                    items = timeline.GetItemListInTrack(kind, track_index) or []
                except Exception:
                    items = []
                for item in items:
                    try:
                        uid = item.GetUniqueId()
                        if uid not in pending or uid in seen:
                            continue
                        seen.add(uid)
                        wanted = targets[uid][1] if enabled is None else enabled
                        if item.GetClipEnabled() != wanted:
                            if not item.SetClipEnabled(wanted):
                                last_error = "达芬奇拒绝设置片段状态"
                            time.sleep(0.05)
                        if item.GetClipEnabled() == wanted:
                            pending.discard(uid)
                    except Exception as exc:
                        last_error = str(exc)
                        continue
        if not pending:
            return len(targets)
        time.sleep(0.25)

    action = "恢复" if enabled is None else ("启用" if enabled else "停用")
    names = "、".join(targets[uid][0] for uid in sorted(pending)[:3])
    if len(pending) > 3:
        names += " 等"
    raise RuntimeError(
        "未能%s音乐片段（%s），已停止导出：%s"
        % (action, names, last_error or "状态回读不一致")
    )


def fmt_srt_time(seconds):
    total = max(0, int(round(seconds * 1000)))
    hours, total = divmod(total, 3600000)
    minutes, total = divmod(total, 60000)
    secs, millis = divmod(total, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


BOLD_TAG_RE = re.compile(r"</?b(?:\s[^>]*)?>", re.IGNORECASE)


def clean_srt_text(text):
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u2028", "\n").replace("\u2029", "\n")
    text = BOLD_TAG_RE.sub("", text)
    return text.strip()


def build_srt_text(timeline, fps):
    start_frame = timeline.GetStartFrame()
    cues = []
    count = int(timeline.GetTrackCount("subtitle") or 0)
    for track_index in range(1, count + 1):
        for item in timeline.GetItemListInTrack("subtitle", track_index) or []:
            try:
                text = item.GetName() or ""
                start = item.GetStart()
                end = item.GetEnd()
            except Exception:
                continue
            text = clean_srt_text(text)
            if not text:
                continue
            cues.append((start, end, text))
    cues.sort(key=lambda row: (row[0], row[1]))
    blocks = []
    for index, (start, end, text) in enumerate(cues, 1):
        blocks.append(
            "%d\r\n%s --> %s\r\n%s\r\n"
            % (index, fmt_srt_time((start - start_frame) / fps),
               fmt_srt_time((end - start_frame) / fps), text)
        )
    return "\r\n".join(blocks) + ("\r\n" if blocks else ""), len(cues)


def write_srt(timeline, path, fps):
    text, count = build_srt_text(timeline, fps)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return count


def make_render_settings(job, target_dir, custom_name, with_subtitles):
    mode = job.get("subtitleMode") or "burnin"
    subtitle_format = "EmbeddedCaptions" if mode == "embedded" else "BurnIn"
    return {
        "TargetDir": target_dir,
        "CustomName": custom_name,
        "SelectAllFrames": True,
        "ExportVideo": True,
        "ExportAudio": True,
        "ExportSubtitle": bool(with_subtitles),
        "SubtitleFormat": subtitle_format,
    }


def output_filename_for(project, job_id, fallback):
    try:
        for info in project.GetRenderJobList() or []:
            if info.get("JobId") == job_id:
                return info.get("OutputFilename") or fallback
    except Exception:
        pass
    return fallback


def cleanup_unfinished_job(project, job_id):
    if not job_id:
        return
    try:
        status = project.GetRenderJobStatus(job_id) or {}
        if status.get("JobStatus") == "Complete":
            return
        project.DeleteRenderJob(job_id)
    except Exception:
        pass


def wait_for_render(project, job_id, job, job_path, cancel_path):
    last_save = 0.0
    idle_since = time.monotonic()
    while True:
        if os.path.exists(cancel_path):
            raise CancelRequested()
        try:
            status = project.GetRenderJobStatus(job_id) or {}
        except Exception:
            status = {}
        state = status.get("JobStatus") or ""
        percent = status.get("CompletionPercentage")
        if percent is not None:
            job["percent"] = int(percent)
        if time.time() - last_save >= 0.8:
            save_job(job_path, job)
            last_save = time.time()
        if state == "Complete":
            job["percent"] = 100
            save_job(job_path, job)
            return
        if state in ("Failed", "Cancelled", "Background Render Cancelled", "Remote Render Cancelled"):
            raise RuntimeError(status.get("Error") or ("渲染状态：" + state))
        if project.IsRenderingInProgress():
            idle_since = time.monotonic()
        elif time.monotonic() - idle_since > 30:
            raise RuntimeError("渲染未启动或已停止，队列状态：" + (state or "未知"))
        time.sleep(1.0)


def main():
    job_path = sys.argv[1]
    job = read_json(job_path)
    cancel_path = job.get("cancelFile") or (job_path + ".cancel")
    project = None
    original_timeline = None
    touched_delivery = False
    try:
        _resolve, _manager, project = connect()
        if project.IsRenderingInProgress():
            raise RuntimeError("达芬奇正在渲染，请等渲染结束再开始批量导出")
        for info in project.GetRenderJobList() or []:
            status = project.GetRenderJobStatus(info.get("JobId")) or {}
            if (status.get("JobStatus") or "") not in ("Complete", "Cancelled", "Failed"):
                raise RuntimeError("渲染队列里还有未完成的任务，请先处理完再批量导出")
        current = project.GetCurrentTimeline()
        original_timeline = current
        original_id = current.GetUniqueId() if current is not None else None

        by_id = {}
        for index in range(1, int(project.GetTimelineCount() or 0) + 1):
            timeline = project.GetTimelineByIndex(index)
            by_id[timeline.GetUniqueId()] = timeline

        variants = [v for v in job.get("variants") or [] if v in VARIANTS]
        timeline_ids = list(job.get("timelineIds") or [])
        job["variants"] = variants
        job["episodesTotal"] = len(timeline_ids)
        job["outputsTotal"] = len(timeline_ids) * len(variants)
        job["outputsDone"] = 0
        job["failed"] = 0
        job["results"] = []
        job["episodeIndex"] = 0
        job["episodeName"] = ""
        job["stage"] = variants[0] if variants else ""
        job["percent"] = 0
        job["state"] = "running"
        job["error"] = None
        job["startedAt"] = job.get("startedAt") or now_text()
        job["finishedAt"] = None
        save_job(job_path, job)

        # The SRT must use the video's actual output fps (its frames are
        # reinterpreted at the Deliver setting's rate). Each AddRenderJob below
        # refreshes this from RenderJobInfo.FrameRate; otherwise use the last
        # job's rate and finally the timeline rate.
        if not job.get("outputFps"):
            try:
                recent = project.GetRenderJobList() or []
                if recent and recent[-1].get("FrameRate"):
                    job["outputFps"] = float(recent[-1]["FrameRate"])
            except Exception:
                pass
        music_color = job.get("musicColor") or "Purple"
        out_dir = job["outDir"]
        os.makedirs(out_dir, exist_ok=True)

        for episode_index, timeline_id in enumerate(timeline_ids):
            if os.path.exists(cancel_path):
                raise CancelRequested()
            timeline = by_id.get(timeline_id)
            if timeline is None:
                job["failed"] += 1
                job["results"].append({
                    "episode": "", "episodeId": timeline_id, "kind": "", "name": "",
                    "ok": False, "path": None, "error": "找不到这条时间线",
                })
                save_job(job_path, job)
                continue

            episode_name = timeline.GetName()
            folder_name = safe_name(episode_name)
            job["episodeIndex"] = episode_index
            job["episodeName"] = episode_name
            job["episodeId"] = timeline_id
            save_job(job_path, job)

            try:
                active = project.GetCurrentTimeline()
                if (not active or active.GetUniqueId() != timeline_id) and not project.SetCurrentTimeline(timeline):
                    raise RuntimeError("无法切换到时间线：" + episode_name)
                time.sleep(0.25)
            except Exception as exc:
                job["failed"] += 1
                job["results"].append({
                    "episode": episode_name, "episodeId": timeline_id, "kind": "",
                    "name": "", "ok": False, "path": None, "error": str(exc),
                })
                save_job(job_path, job)
                continue

            for variant in variants:
                if os.path.exists(cancel_path):
                    raise CancelRequested()
                job["stage"] = variant
                job["percent"] = 0
                save_job(job_path, job)
                job_id = None
                music = {}
                started = False
                try:
                    if variant == "srt":
                        path = os.path.join(out_dir, VARIANT_DIRS["srt"], folder_name + ".srt")
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        srt_fps = float(job.get("outputFps") or project.GetSetting("timelineFrameRate") or 24.0)
                        cue_count = write_srt(timeline, path, srt_fps)
                        job["outputsDone"] += 1
                        job["results"].append({
                            "episode": episode_name, "episodeId": timeline_id, "kind": "srt",
                            "name": VARIANTS["srt"], "ok": True, "path": path,
                            "cues": cue_count, "error": None,
                        })
                        save_job(job_path, job)
                        continue

                    preset = job.get("preset") or ""
                    if preset and not project.LoadRenderPreset(preset):
                        raise RuntimeError("找不到渲染预设：" + preset)
                    variant_dir = os.path.join(out_dir, VARIANT_DIRS[variant])
                    os.makedirs(variant_dir, exist_ok=True)
                    for clip in collect_music_items(timeline, music_color):
                        uid, previous = clip.GetUniqueId(), clip.GetClipEnabled()
                        if not uid or previous is None:
                            raise RuntimeError("无法读取音乐片段状态，跳过本次渲染")
                        music[uid] = (clip.GetName() or uid, bool(previous))
                    set_music_enabled(timeline, music, variant != 'noMusic')
                    time.sleep(0.2)
                    touched_delivery = True
                    ok = project.SetRenderSettings(make_render_settings(
                        job, variant_dir, folder_name, with_subtitles=(variant == "full"),
                    ))
                    if not ok:
                        raise RuntimeError("Resolve 拒绝了渲染设置")
                    job_id = project.AddRenderJob()
                    if not job_id:
                        raise RuntimeError("AddRenderJob 没有返回任务 ID")
                    try:
                        info = next((row for row in (project.GetRenderJobList() or [])
                                     if row.get("JobId") == job_id), None)
                        if info and info.get("FrameRate"):
                            job["outputFps"] = float(info["FrameRate"])
                    except Exception:
                        pass
                    try:
                        started = project.StartRendering([job_id])
                        if not started:
                            raise RuntimeError("达芬奇拒绝启动，请检查交付页路径、编码设置和队列")
                    except Exception as exc:
                        raise RuntimeError("StartRendering 失败：" + str(exc))
                    wait_for_render(project, job_id, job, job_path, cancel_path)
                    filename = output_filename_for(project, job_id, folder_name + ".mp4")
                    path = os.path.join(variant_dir, filename)
                    if not os.path.isfile(path):
                        raise RuntimeError("渲染完成但找不到输出文件：" + path)
                    job["outputsDone"] += 1
                    job["results"].append({
                        "episode": episode_name, "episodeId": timeline_id, "kind": variant,
                        "name": VARIANTS[variant], "ok": True, "path": path, "error": None,
                    })
                    save_job(job_path, job)
                except CancelRequested:
                    # Stop the active render before restoring clip states. Resolve
                    # ignores SetClipEnabled while a render is still running.
                    try:
                        if started and project.IsRenderingInProgress():
                            project.StopRendering()
                            for _ in range(30):
                                if not project.IsRenderingInProgress():
                                    break
                                time.sleep(1.0)
                            time.sleep(0.25)
                    except Exception:
                        pass
                    cleanup_unfinished_job(project, job_id)
                    raise
                except Exception as exc:
                    job["failed"] += 1
                    job["results"].append({
                        "episode": episode_name, "episodeId": timeline_id, "kind": variant,
                        "name": VARIANTS.get(variant, variant), "ok": False,
                        "path": None, "error": str(exc),
                    })
                    save_job(job_path, job)
                    try:
                        if started and project.IsRenderingInProgress():
                            project.StopRendering()
                            for _ in range(30):
                                if not project.IsRenderingInProgress():
                                    break
                                time.sleep(1.0)
                    except Exception:
                        pass
                    cleanup_unfinished_job(project, job_id)
                finally:
                    if music:
                        set_music_enabled(timeline, music)

        if job["failed"]:
            first = next(row for row in job["results"] if not row["ok"])
            raise RuntimeError("%s %s：%s" % (first['episode'], first['name'], first['error']))
        job["state"] = "done"
        job["percent"] = 100
        job["finishedAt"] = now_text()
        save_job(job_path, job)
    except CancelRequested:
        job["state"] = "cancelled"
        job["finishedAt"] = now_text()
        save_job(job_path, job)
    except Exception as exc:
        job["state"] = "failed"
        job["error"] = str(exc)
        job["finishedAt"] = now_text()
        save_job(job_path, job)
    finally:
        try:
            if project is not None and original_timeline is not None:
                if project.GetCurrentTimeline().GetUniqueId() != original_id:
                    project.SetCurrentTimeline(original_timeline)
                if touched_delivery and not project.IsRenderingInProgress():
                    project.SetRenderSettings({'TargetDir': os.path.abspath(out_dir),
                                               'CustomName': safe_name(original_timeline.GetName())})
        except Exception:
            pass


if __name__ == "__main__":
    main()
