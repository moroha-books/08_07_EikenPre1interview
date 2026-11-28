"""英検準1級 面接練習 - 音声(mp3)生成スクリプト（Azure AI Speech 版）

準備:
    pip install requests
    Azure ポータルで「音声 (Speech)」リソースを作成し、キーとリージョンを確認

    # Windows (PowerShell)
    $env:AZURE_SPEECH_KEY="あなたのキー"
    $env:AZURE_SPEECH_REGION="japaneast"
    # Mac / Linux
    export AZURE_SPEECH_KEY="あなたのキー"
    export AZURE_SPEECH_REGION="japaneast"

使い方:
    python make_audio.py            # 未作成の音声だけ作る
    python make_audio.py --force    # 全部作り直す

data.json と同じフォルダで実行してください。audio/ フォルダに mp3 ができます。
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape

import requests

BASE = Path(__file__).resolve().parent
AUDIO = BASE / "audio"

KEY = os.environ.get("AZURE_SPEECH_KEY", "")
REGION = os.environ.get("AZURE_SPEECH_REGION", "japaneast")
ENDPOINT = f"https://{REGION}.tts.speech.microsoft.com/cognitiveservices/v1"
OUTPUT_FORMAT = "audio-24khz-48kbitrate-mono-mp3"

# 読み上げ速度（例: "-10%" でゆっくり、"+0%" で標準）
RATE_EXAMINER = "-5%"
RATE_MODEL = "-5%"
RATE_NARRATION = "-8%"   # ナレーションの手本は少しゆっくり


def build_jobs(data):
    v_ex = data["voices"]["examiner"]
    v_md = data["voices"]["model"]
    jobs = []  # (path, text, voice, rate)

    for c in data["common"]:
        jobs.append((AUDIO / "common" / f"{c['id']}.mp3", c["text"], v_ex, RATE_EXAMINER))

    for s in data["sets"]:
        d = AUDIO / s["id"]
        # 面接官（質問）
        for k in ("q1", "q2", "q3", "q4"):
            jobs.append((d / f"{k}.mp3", s[k], v_ex, RATE_EXAMINER))
        # 模範（受験者役）
        jobs.append((d / "narration.mp3", s["narration"], v_md, RATE_NARRATION))
        jobs.append((d / "a1.mp3", s["a1"], v_md, RATE_MODEL))
        for n in (2, 3, 4):
            for side in ("yes", "no"):
                k = f"a{n}_{side}"
                jobs.append((d / f"{k}.mp3", s[k], v_md, RATE_MODEL))
    return jobs


def ssml(text, voice, rate):
    return (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
        f'<voice name="{voice}"><prosody rate="{rate}">{escape(text)}</prosody></voice></speak>'
    )


def make_one(job, force):
    path, text, voice, rate = job
    if path.exists() and path.stat().st_size > 0 and not force:
        return "skip"
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = {
        "Ocp-Apim-Subscription-Key": KEY,
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": OUTPUT_FORMAT,
        "User-Agent": "eiken-pre1-practice",
    }
    body = ssml(text, voice, rate).encode("utf-8")
    err = "retry limit"
    for attempt in range(4):
        try:
            r = requests.post(ENDPOINT, headers=headers, data=body, timeout=60)
            if r.status_code == 200 and r.content:
                tmp = path.with_suffix(".part")
                tmp.write_bytes(r.content)
                tmp.replace(path)  # 完成してから本来の名前にする
                return "ok"
            if r.status_code in (401, 403):
                print(f"  認証エラー({r.status_code})：AZURE_SPEECH_KEY / AZURE_SPEECH_REGION を確認してください")
                return "ng"
            if r.status_code == 429:  # 無料枠(F0)の回数制限。少し待って再試行
                time.sleep(5 * (attempt + 1))
                continue
            err = f"HTTP {r.status_code} {r.text[:200]}"
        except requests.RequestException as e:
            err = str(e)
        time.sleep(2)
    print(f"  失敗: {path.relative_to(BASE)} ({err})")
    return "ng"


def main():
    if not KEY:
        sys.exit("環境変数 AZURE_SPEECH_KEY が設定されていません（このファイル冒頭の説明を参照）。")
    force = "--force" in sys.argv
    data = json.loads((BASE / "data.json").read_text(encoding="utf-8"))
    jobs = build_jobs(data)
    print(f"{len(jobs)} 個の音声を確認します…（リージョン: {REGION}）")
    with ThreadPoolExecutor(max_workers=3) as ex:  # 同時接続数（F0無料枠なら 1〜2 推奨）
        results = list(ex.map(lambda j: make_one(j, force), jobs))
    print(f"作成: {results.count('ok')} / スキップ: {results.count('skip')} / 失敗: {results.count('ng')}")
    if results.count("ng"):
        print("失敗したものは、もう一度このスクリプトを実行すると作り直せます。")


if __name__ == "__main__":
    main()
