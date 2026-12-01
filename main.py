import sys
import os
import re
import html
import json
import shutil
import zipfile
import tempfile
import time
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QFileDialog, QLabel, QMessageBox
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtCore import QUrl, QTimer, QObject, pyqtSlot
from PyQt6.QtWebChannel import QWebChannel


class ChatParser:
    @staticmethod
    def find_chats(root_dir: str) -> list[dict]:
        chats = []
        root_path = Path(root_dir)
        
        if (root_path / "chat-0.txt").exists():
            parsed_data = ChatParser.parse_chat_file(root_path / "chat-0.txt", root_path)
            parsed_data["id"] = root_path.name
            parsed_data["folder_name"] = root_path.name
            parsed_data["folder_path"] = str(root_path.resolve())
            chats.append(parsed_data)
            return chats

        chats_dirs = list(root_path.rglob("chats"))
        if not chats_dirs:
            return chats

        chats_base = chats_dirs[0]
        for item in sorted(chats_base.iterdir()):
            if item.is_dir():
                chat_file = item / "chat-0.txt"
                if chat_file.exists():
                    parsed_data = ChatParser.parse_chat_file(chat_file, item)
                    parsed_data["id"] = item.name
                    parsed_data["folder_name"] = item.name
                    parsed_data["folder_path"] = str(item.resolve())
                    chats.append(parsed_data)
        return chats

    @staticmethod
    def parse_chat_file(chat_file: Path, chat_folder: Path) -> dict:
        with open(chat_file, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

        saved_translations = {}
        trans_file = chat_folder / "translations.json"
        if trans_file.exists():
            try:
                with open(trans_file, "r", encoding="utf-8") as tf:
                    saved_translations = json.load(tf)
                print(f"[DEBUG] Wczytano zapisane tłumaczenia z {trans_file}")
            except Exception as e:
                print(f"[DEBUG] Błąd wczytywania {trans_file}: {e}")

        first_msg_match = re.search(r"^(From:|System Message)", content, re.MULTILINE)
        if first_msg_match:
            header_text = content[:first_msg_match.start()].strip()
            body_text = content[first_msg_match.start():].strip()
        else:
            header_text = content.strip()
            body_text = ""

        metadata = {}
        participants = []
        for line in header_text.splitlines():
            if ":" in line:
                key, val = line.split(":", 1)
                key = key.strip()
                val = val.strip()
                metadata[key] = val
                if key.lower() in {"uczestnicy", "participants"}:
                    participants = [p.strip() for p in val.split(",") if p.strip()]

        raw_blocks = re.split(r"\n-{10,}\n", body_text)
        messages = []

        for idx, block in enumerate(raw_blocks):
            block = block.strip()
            if not block:
                continue

            msg_id = f"msg_{idx}"
            msg = {
                "msg_id": msg_id,
                "is_system": False,
                "is_owner": False,
                "sender": "",
                "timestamp": "",
                "source_app": "",
                "attachments": [],
                "text": "",
                "translated_text": saved_translations.get(msg_id, "")
            }

            lines = block.splitlines()
            line_idx = 0
            in_attachments = False
            in_content = False
            content_lines = []

            while line_idx < len(lines):
                line = lines[line_idx]

                if in_content:
                    content_lines.append(line)
                    line_idx += 1
                    continue

                if line.startswith("System Message") or line.startswith("[SYSTEM]"):
                    msg["is_system"] = True
                    in_attachments = False
                elif line.startswith("From:") or line.startswith("Od:"):
                    sender_raw = line.split(":", 1)[1].strip()
                    if "(owner)" in sender_raw or "(właściciel)" in sender_raw:
                        msg["is_owner"] = True
                        sender_raw = sender_raw.replace("(owner)", "").replace("(właściciel)", "").strip()
                    msg["sender"] = sender_raw
                    in_attachments = False
                elif line.startswith("Znacznik czasu:") or line.startswith("Timestamp:"):
                    msg["timestamp"] = line.split(":", 1)[1].strip()
                    in_attachments = False
                elif line.startswith("Aplikacja źródłowa:") or line.startswith("Source App:"):
                    msg["source_app"] = line.split(":", 1)[1].strip()
                    in_attachments = False
                elif line.startswith("Załączniki:") or line.startswith("Attachments:"):
                    in_attachments = True
                elif line.startswith("Treść:") or line.startswith("Content:"):
                    in_attachments = False
                    in_content = True
                    rest = line.split(":", 1)[1].strip()
                    if rest:
                        content_lines.append(rest)
                elif in_attachments and (line.strip().startswith("#") or "." in line):
                    att_path_raw = line.strip().lstrip("#0123456789: ").replace("\\", "/")
                    if att_path_raw:
                        filename = os.path.basename(att_path_raw)
                        local_file = chat_folder / "attachments0" / filename
                        
                        if not local_file.exists():
                            alt_file = chat_folder.parent.parent / att_path_raw
                            if alt_file.exists():
                                local_file = alt_file

                        ext = local_file.suffix.lower()
                        att_type = "file"
                        if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}:
                            att_type = "image"
                        elif ext in {".opus", ".mp3", ".ogg", ".wav", ".m4a", ".aac"}:
                            att_type = "audio"
                        elif ext in {".mp4", ".webm", ".mov", ".avi", ".mkv"}:
                            att_type = "video"

                        msg["attachments"].append({
                            "name": filename,
                            "path": str(local_file.resolve()) if local_file.exists() else "",
                            "url": local_file.resolve().as_uri() if local_file.exists() else "",
                            "exists": local_file.exists(),
                            "type": att_type,
                            "ext": ext
                        })

                line_idx += 1

            msg["text"] = "\n".join(content_lines).strip()
            messages.append(msg)

        display_name = metadata.get("Uczestnicy", metadata.get("Participants", chat_folder.name))
        if len(display_name) > 45:
            display_name = display_name[:42] + "..."

        return {
            "title": display_name,
            "metadata": metadata,
            "participants": participants,
            "messages": messages,
            "msg_count": len(messages),
            "has_saved_translations": bool(saved_translations)
        }


class ModelScanner:
    @staticmethod
    def get_models_info() -> dict:
        models_info = {}
        resources_path = Path("resources/models")
        
        if resources_path.exists() and resources_path.is_dir():
            for item in resources_path.rglob("*"):
                if item.is_dir() and ((item / "config.json").exists() or list(item.glob("*.json"))):
                    model_name = str(item.relative_to(resources_path)).replace("\\", "/")
                    sources = []
                    targets = []
                    
                    lang_json_path = item / "languages.json"
                    if lang_json_path.exists():
                        try:
                            with open(lang_json_path, "r", encoding="utf-8") as f:
                                data = json.load(f)
                                if isinstance(data, dict):
                                    if "source" in data:
                                        sources = [data["source"]] if isinstance(data["source"], str) else data["source"]
                                    if "targets" in data:
                                        t_data = data["targets"]
                                        if isinstance(t_data, list):
                                            for t in t_data:
                                                if isinstance(t, dict) and "code" in t:
                                                    targets.append(t["code"])
                                                elif isinstance(t, str):
                                                    targets.append(t)
                                elif isinstance(data, list):
                                    for t in data:
                                        if isinstance(t, dict) and "code" in t:
                                            targets.append(t["code"])
                                        elif isinstance(t, str):
                                            targets.append(t)
                        except Exception as e:
                            print(f"[DEBUG] Błąd odczytu languages.json dla {model_name}: {e}")
                    
                    if not sources or not targets:
                        match = re.search(r"opus-mt-([a-z]{2})-([a-z]{2,4})", item.name.lower())
                        if match:
                            src, tgt = match.groups()
                            sources = [src]
                            targets = [tgt]
                        elif "en-zlw" in item.name.lower():
                            sources = ["en"]
                            targets = ["pl", "cs", "sk", "zlw"]
                        else:
                            sources = ["en"]
                            targets = ["pl"]

                    models_info[model_name] = {
                        "sources": sources,
                        "targets": targets
                    }
                    
        return models_info


class TranslatorEngine:
    @staticmethod
    def _run_single_translation(text: str, model_name: str, target_lang: str) -> str:
        if not text.strip():
            return text

        prefix_map = {
            "pl": ">>pol<<",
            "cs": ">>ces<<",
            "sk": ">>slk<<",
            "zlw": ">>zlw<<",
            "de": ">>deu<<",
            "fr": ">>fra<<",
            "es": ">>spa<<",
            "en": ">>eng<<",
            "ru": ">>rus<<",
            "uk": ">>ukr<<"
        }
        prefix = prefix_map.get(target_lang, f">>{target_lang}<<")
        model_path = Path("resources/models") / model_name
        
        has_weights = model_path.exists() and (
            list(model_path.glob("*.bin")) or 
            list(model_path.glob("*.safetensors")) or 
            list(model_path.glob("*.pt"))
        )

        if has_weights:
            try:
                from transformers import MarianMTModel, MarianTokenizer
                tokenizer = MarianTokenizer.from_pretrained(str(model_path))
                model = MarianMTModel.from_pretrained(str(model_path))
                
                prefixed_text = f"{prefix} {text}"
                inputs = tokenizer([prefixed_text], return_tensors="pt", padding=True)
                translated_ids = model.generate(**inputs)
                return tokenizer.decode(translated_ids[0], skip_special_tokens=True)
            except Exception as e:
                print(f"[DEBUG PYTHON] Błąd transformers: {e}")
                return f"[Błąd tłumaczenia: {e}]"
        else:
            return f"{prefix} {text} (Brak wag dla {model_name})"

    @staticmethod
    def translate_with_plan(text: str, plan: list, all_models_info: dict) -> str:
        if not text.strip():
            return text
        current_text = text
        for step in plan:
            m_name = step["model"]
            tgt = step["target"]
            current_text = TranslatorEngine._run_single_translation(current_text, m_name, tgt)
        return current_text


class HTMLGenerator:
    @staticmethod
    def build_html(chats_data: list[dict], models_info: dict) -> str:
        chats_json = json.dumps(chats_data, ensure_ascii=False)
        models_info_json = json.dumps(models_info, ensure_ascii=False)

        all_sources = set()
        all_targets = set()
        for m_data in models_info.values():
            for s in m_data["sources"]:
                all_sources.add(s)
            for t in m_data["targets"]:
                all_targets.add(t)

        if not all_sources:
            all_sources = {"en", "ru"}
        if not all_targets:
            all_targets = {"pl", "en", "cs"}

        source_options = "".join([f'<option value="{s}">{s.upper()}</option>' for s in sorted(all_sources)])
        target_options = "".join([f'<option value="{t}">{t.upper()}</option>' for t in sorted(all_targets)])

        html_template = """<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<title>Przeglądarka Czatu</title>
<style>
    :root {
        --bg-app: #eef1f5;
        --bg-panel: #ffffff;
        --bg-chat: #efeae2;
        --border-color: #dce1e7;
        --primary: #008069;
        --primary-light: #e7f8f3;
        --bubble-out: #d9fdd3;
        --bubble-in: #ffffff;
        --bubble-sys: #e2e5e9;
        --text-main: #111b21;
        --text-muted: #667781;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
    body { background-color: var(--bg-app); color: var(--text-main); height: 100vh; overflow: hidden; display: flex; }
    .layout { display: grid; grid-template-columns: 1fr 340px; width: 100%; height: 100vh; }

    .panel-header { padding: 14px 18px; background: #f8f9fa; border-bottom: 1px solid var(--border-color); font-weight: 600; font-size: 14px; display: flex; justify-content: space-between; align-items: center; }

    .col-center { display: flex; flex-direction: column; background-color: var(--bg-chat); background-image: radial-gradient(#d1ccc0 0.75px, transparent 0.75px); background-size: 18px 18px; overflow: hidden; position: relative; }
    .chat-topbar { padding: 14px 20px; background: #f8f9fa; border-bottom: 1px solid var(--border-color); font-weight: 600; font-size: 15px; display: flex; justify-content: space-between; align-items: center; }
    .badge-saved { background: #e7f8f3; color: #008069; border: 1px solid #008069; font-size: 11px; padding: 2px 8px; border-radius: 12px; font-weight: 600; }
    .messages-container { flex: 1; overflow-y: auto; padding: 20px 28px; display: flex; flex-direction: column; gap: 10px; }

    .msg-system { align-self: center; background-color: var(--bubble-sys); color: #4a5568; font-size: 12.5px; padding: 7px 14px; border-radius: 10px; max-width: 75%; text-align: center; box-shadow: 0 1px 1px rgba(0,0,0,0.06); }
    .msg-row-wrapper { display: flex; align-items: flex-start; gap: 8px; max-width: 74%; }
    .msg-row-wrapper.incoming { align-self: flex-start; }
    .msg-row-wrapper.outgoing { align-self: flex-end; flex-direction: row-reverse; }
    .msg-checkbox { margin-top: 14px; cursor: pointer; width: 16px; height: 16px; }
    .msg-row { display: flex; flex-direction: column; flex: 1; }

    .bubble { padding: 8px 12px; border-radius: 10px; box-shadow: 0 1px 2px rgba(0,0,0,0.1); position: relative; word-wrap: break-word; }
    .msg-row-wrapper.incoming .bubble { background-color: var(--bubble-in); border-top-left-radius: 2px; }
    .msg-row-wrapper.outgoing .bubble { background-color: var(--bubble-out); border-top-right-radius: 2px; }
    .sender-name { font-size: 12px; font-weight: 700; color: #006655; margin-bottom: 4px; }
    .msg-text { font-size: 14px; line-height: 1.42; white-space: pre-wrap; }
    .translation-box { margin-top: 6px; padding-top: 6px; border-top: 1px dashed rgba(0,0,0,0.15); font-size: 13.5px; color: #0d47a1; font-style: italic; }
    .msg-meta { font-size: 11px; color: var(--text-muted); text-align: right; margin-top: 4px; }

    .attachment-box { margin: 4px 0 6px 0; }
    .att-image { max-width: 260px; max-height: 260px; border-radius: 8px; cursor: zoom-in; display: block; object-fit: cover; }
    .audio-wrapper { background: rgba(0, 0, 0, 0.04); border-radius: 8px; padding: 6px 8px; }
    .audio-trigger { display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 12.5px; color: var(--primary); }
    audio { width: 100%; height: 32px; margin-top: 4px; }
    .video-placeholder { width: 260px; height: 150px; background: #1c242b; color: #fff; border-radius: 8px; display: flex; flex-direction: column; align-items: center; justify-content: center; cursor: pointer; gap: 6px; font-size: 12px; }
    video { max-width: 280px; border-radius: 8px; display: block; }
    .file-card { display: inline-flex; align-items: center; gap: 6px; padding: 6px 10px; background: rgba(0,0,0,0.05); border-radius: 6px; text-decoration: none; color: var(--text-main); font-size: 12px; }

    .col-right { background: var(--bg-panel); border-left: 1px solid var(--border-color); display: flex; flex-direction: column; overflow-y: auto; }
    .info-body { padding: 16px; display: flex; flex-direction: column; gap: 16px; }
    .section-box { background: #f8f9fa; border: 1px solid var(--border-color); border-radius: 8px; padding: 12px; }
    .section-box h4 { font-size: 12.5px; text-transform: uppercase; color: var(--text-muted); margin-bottom: 8px; }
    .form-group { margin-bottom: 10px; }
    .form-group label { display: block; font-size: 11.5px; font-weight: 600; margin-bottom: 4px; color: var(--text-main); }

    select, input[type="text"] { width: 100%; padding: 7px; border-radius: 6px; border: 1px solid var(--border-color); font-size: 12.5px; background: #fff; outline: none; }
    .btn { width: 100%; padding: 8px 12px; border-radius: 6px; border: none; font-weight: 600; font-size: 12.5px; cursor: pointer; margin-top: 6px; text-align: center; }
    .btn-primary { background: var(--primary); color: #fff; }
    .btn-primary:hover { background: #006a55; }
    .btn-secondary { background: #e2e8f0; color: #334155; }
    .btn-secondary:hover { background: #cbd5e1; }
    .btn-save { background: #0d47a1; color: #fff; }
    .btn-save:hover { background: #08306b; }

    .info-item { margin-bottom: 8px; font-size: 13px; }
    .info-label { font-weight: 600; font-size: 11.5px; color: var(--text-muted); display: block; }
    .route-info { font-size: 11.5px; color: #0d47a1; background: #e3f2fd; padding: 6px; border-radius: 4px; margin-top: 6px; }

    /* Modal stylings */
    .modal { display: none; position: fixed; inset: 0; background: rgba(0, 0, 0, 0.6); z-index: 10000; align-items: center; justify-content: center; }
    .modal.open { display: flex; }
    .modal-content { background: #fff; padding: 22px; border-radius: 10px; width: 440px; box-shadow: 0 4px 20px rgba(0,0,0,0.2); }
    .modal-content h3 { font-size: 15px; margin-bottom: 14px; color: var(--text-main); }

    .loading-overlay { display: none; position: absolute; inset: 0; background: rgba(255, 255, 255, 0.85); z-index: 999; flex-direction: column; align-items: center; justify-content: center; gap: 12px; }
    .loading-overlay.active { display: flex; }
    .spinner { width: 40px; height: 40px; border: 4px solid #e2e8f0; border-top: 4px solid var(--primary); border-radius: 50%; animation: spin 0.8s linear infinite; }
    @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
    .loading-text { font-weight: 600; font-size: 14px; color: var(--primary); }

    .lightbox { display: none; position: fixed; inset: 0; background: rgba(0, 0, 0, 0.88); z-index: 9999; align-items: center; justify-content: center; flex-direction: column; padding: 24px; }
    .lightbox.open { display: flex; }
    .lightbox img { max-width: 92vw; max-height: 85vh; border-radius: 6px; }
    .lightbox-close { position: absolute; top: 18px; right: 26px; color: #fff; font-size: 32px; cursor: pointer; }
    .empty-state { margin: auto; text-align: center; color: var(--text-muted); font-size: 14px; }
</style>
</head>
<body>

<div class="layout">
    <div class="col-center">
        <div class="loading-overlay" id="loadingOverlay">
            <div class="spinner"></div>
            <div class="loading-text" id="loadingText">Tłumaczenie w toku...</div>
        </div>

        <div class="chat-topbar" id="chatTopbar">
            <span id="chatTitleText">Brak wczytanego czatu</span>
            <span id="savedBadge" class="badge-saved" style="display:none;">✓ Wczytano zapisane tłumaczenia</span>
        </div>
        <div class="messages-container" id="messagesContainer">
            <div class="empty-state">Otwórz katalog z czatem lub archiwum ZIP z górnego menu</div>
        </div>
    </div>

    <div class="col-right">
        <div class="panel-header">Zarządzanie i Tłumaczenie</div>
        <div class="info-body">
            
            <div class="section-box">
                <h4>Tłumaczenie Treści</h4>
                <div class="form-group">
                    <label>Język źródłowy:</label>
                    <select id="srcLang" onchange="onLanguageChange()">
                        __SOURCE_OPTIONS__
                    </select>
                </div>
                <div class="form-group">
                    <label>Język docelowy:</label>
                    <select id="tgtLang" onchange="onLanguageChange()">
                        __TARGET_OPTIONS__
                    </select>
                </div>
                <div class="form-group">
                    <label>Wybór modelu / Ścieżki:</label>
                    <select id="transModelChoice" onchange="onModelChoiceChange()">
                    </select>
                </div>
                <div id="routeInfoBox" class="route-info" style="display:none;"></div>

                <button class="btn btn-primary" onclick="requestTranslation('all')">Tłumacz wszystkie</button>
                <button class="btn btn-secondary" onclick="requestTranslation('selected')">Tłumacz zaznaczone</button>
                <button class="btn btn-save" onclick="saveTranslations()">💾 Zapisz tłumaczenia</button>
            </div>

            <div class="section-box">
                <h4>Raporty</h4>
                <button class="btn btn-primary" onclick="openReportModal()">📊 Utwórz raport...</button>
            </div>

            <div class="section-box">
                <h4>Informacje o konwersacji</h4>
                <div id="infoBodyContent">
                    <div class="empty-state" style="font-size:12px;">Brak danych</div>
                </div>
            </div>

        </div>
    </div>
</div>

<!-- Modal kreatora raportów -->
<div class="modal" id="reportModal">
    <div class="modal-content">
        <h3>Kreator Raportu</h3>
        <div class="form-group">
            <label>Nazwa katalogu raportu:</label>
            <input type="text" id="repDirName" value="raport_wyniki">
        </div>
        <div class="form-group">
            <label>Nazwa pliku raportu:</label>
            <input type="text" id="repFileName" value="raport_czatu">
        </div>
        <div class="form-group">
            <label>Miejsce zapisania:</label>
            <div style="display: flex; gap: 6px;">
                <input type="text" id="repDirPath" readonly placeholder="Wybierz katalog...">
                <button class="btn btn-secondary" style="width: 110px; margin-top:0;" onclick="browseReportDir()">Przeglądaj</button>
            </div>
        </div>
        <div class="form-group">
            <label>Formaty raportu:</label>
            <div style="display: flex; gap: 20px; margin-top: 4px;">
                <label style="font-weight: normal; display: flex; align-items: center; gap: 5px; cursor: pointer;"><input type="checkbox" id="repFormatHtml" checked> HTML</label>
                <label style="font-weight: normal; display: flex; align-items: center; gap: 5px; cursor: pointer;"><input type="checkbox" id="repFormatPdf"> PDF</label>
            </div>
        </div>
        <div class="form-group" style="margin-top: 12px;">
            <label style="font-weight: normal; display: flex; align-items: center; gap: 6px; cursor: pointer;">
                <input type="checkbox" id="repIncludeAttachments" checked> Dołącz załączniki (kopiuj folder dla HTML / osadź dla PDF)
            </label>
        </div>
        <div style="display: flex; gap: 10px; margin-top: 18px;">
            <button class="btn btn-primary" onclick="submitReportModal()">Generuj</button>
            <button class="btn btn-secondary" onclick="closeReportModal()" style="margin-top:0;">Anuluj</button>
        </div>
    </div>
</div>

<div class="lightbox" id="lightbox" onclick="closeLightbox(event)">
    <span class="lightbox-close" onclick="forceCloseLightbox()">&times;</span>
    <img id="lightboxImg" src="" alt="Podgląd">
</div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
    const CHATS = __CHATS_JSON__;
    const MODELS_INFO = __MODELS_INFO_JSON__;
    let activeChatIndex = -1;
    let pyBridge = null;

    function initChannel() {
        if (typeof qt !== 'undefined' && qt.webChannelTransport) {
            new QWebChannel(qt.webChannelTransport, function(channel) {
                pyBridge = channel.objects.pyBridge;
                console.log("[DEBUG JS] QWebChannel połączony pomyślnie.");
            });
        } else {
            setTimeout(initChannel, 100);
        }
    }

    function init() {
        if (CHATS.length > 0) {
            selectChat(0);
        }
        onLanguageChange();
        initChannel();
    }

    function findTranslationPlans(src, tgt) {
        let plans = [];
        
        for (const [mName, mData] of Object.entries(MODELS_INFO)) {
            let supportsSrc = mData.sources.includes(src) || mData.sources.includes("*");
            let supportsTgt = mData.targets.includes(tgt) || mData.targets.includes("zlw");
            if (supportsSrc && supportsTgt) {
                plans.push({
                    type: "direct",
                    label: `Bezpośrednio model: ${mName}`,
                    steps: [{ model: mName, target: tgt }]
                });
            }
        }

        if (src !== "en" && tgt !== "en") {
            let srcToEnModels = [];
            let enToTgtModels = [];

            for (const [mName, mData] of Object.entries(MODELS_INFO)) {
                if ((mData.sources.includes(src) || mData.sources.includes("*")) && (mData.targets.includes("en") || mData.targets.includes("eng"))) {
                    srcToEnModels.push(mName);
                }
                if ((mData.sources.includes("en") || mData.sources.includes("*")) && (mData.targets.includes(tgt) || mData.targets.includes("zlw"))) {
                    enToTgtModels.push(mName);
                }
            }

            for (const m1 of srcToEnModels) {
                for (const m2 of enToTgtModels) {
                    plans.push({
                        type: "chain",
                        label: `Dwuetapowo przez EN: ${src} ➔ en (${m1}) ➔ ${tgt} (${m2})`,
                        steps: [
                            { model: m1, target: "en" },
                            { model: m2, target: tgt }
                        ]
                    });
                }
            }
        }

        if (plans.length === 0) {
            plans.push({
                type: "fallback",
                label: "Brak wykrytego modelu - użycie domyślnego",
                steps: [{ model: Object.keys(MODELS_INFO)[0] || "default", target: tgt }]
            });
        }

        return plans;
    }

    function onLanguageChange() {
        const src = document.getElementById('srcLang').value;
        const tgt = document.getElementById('tgtLang').value;
        const choiceSelect = document.getElementById('transModelChoice');
        choiceSelect.innerHTML = '';

        const plans = findTranslationPlans(src, tgt);
        plans.forEach((plan) => {
            const opt = document.createElement('option');
            opt.value = JSON.stringify(plan.steps);
            opt.textContent = plan.label;
            choiceSelect.appendChild(opt);
        });
        onModelChoiceChange();
    }

    function onModelChoiceChange() {
        const choiceSelect = document.getElementById('transModelChoice');
        const routeBox = document.getElementById('routeInfoBox');
        if (choiceSelect.selectedIndex !== -1) {
            routeBox.style.display = 'block';
            routeBox.textContent = "Wybrana ścieżka: " + choiceSelect.options[choiceSelect.selectedIndex].text;
        } else {
            routeBox.style.display = 'none';
        }
    }

    function selectChat(index) {
        activeChatIndex = index;
        const chat = CHATS[index];
        document.getElementById('chatTitleText').textContent = `${chat.folder_name} — ${chat.title}`;
        
        const badge = document.getElementById('savedBadge');
        badge.style.display = chat.has_saved_translations ? 'inline-block' : 'none';
        
        document.getElementById('repDirName').value = `raport_${chat.folder_name}`;
        document.getElementById('repFileName').value = `raport_${chat.folder_name}`;
        
        renderMessages(chat);
        renderInfoPanel(chat);
    }

    function renderMessages(chat) {
        const container = document.getElementById('messagesContainer');
        container.innerHTML = '';

        chat.messages.forEach((msg, idx) => {
            if (msg.is_system) {
                const sysDiv = document.createElement('div');
                sysDiv.className = 'msg-system';
                sysDiv.innerHTML = `<div>${escapeHtml(msg.text)}</div><span style="font-size:10px; color:#718096;">${escapeHtml(msg.timestamp)}</span>`;
                container.appendChild(sysDiv);
                return;
            }

            const rowWrapper = document.createElement('div');
            rowWrapper.className = 'msg-row-wrapper ' + (msg.is_owner ? 'outgoing' : 'incoming');

            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.className = 'msg-checkbox';
            checkbox.dataset.msgId = msg.msg_id;
            rowWrapper.appendChild(checkbox);

            const msgRow = document.createElement('div');
            msgRow.className = 'msg-row';

            let attachmentsHtml = '';
            if (msg.attachments && msg.attachments.length > 0) {
                msg.attachments.forEach((att, attIdx) => {
                    if (!att.exists) {
                        attachmentsHtml += `<div class="attachment-box"><span class="file-card">⚠️ Brak pliku: ${escapeHtml(att.name)}</span></div>`;
                        return;
                    }
                    if (att.type === 'image') {
                        attachmentsHtml += `<div class="attachment-box"><img class="att-image" src="${att.url}" onclick="openLightbox('${att.url}')"></div>`;
                    } else if (att.type === 'audio') {
                        const uid = `audio_${idx}_${attIdx}`;
                        attachmentsHtml += `<div class="attachment-box audio-wrapper" id="wrap_${uid}"><div class="audio-trigger" onclick="activateAudio('${uid}', '${att.url}')">▶ Odtwórz audio (${escapeHtml(att.name)})</div></div>`;
                    } else if (att.type === 'video') {
                        const uid = `video_${idx}_${attIdx}`;
                        attachmentsHtml += `<div class="attachment-box" id="wrap_${uid}"><div class="video-placeholder" onclick="activateVideo('${uid}', '${att.url}')">▶ Odtwórz wideo</div></div>`;
                    } else {
                        attachmentsHtml += `<div class="attachment-box"><a class="file-card" href="${att.url}" target="_blank">📄 ${escapeHtml(att.name)}</a></div>`;
                    }
                });
            }

            const textHtml = msg.text ? `<div class="msg-text">${escapeHtml(msg.text)}</div>` : '';
            const transHtml = msg.translated_text ? `<div class="translation-box">🌐 ${escapeHtml(msg.translated_text)}</div>` : '';

            msgRow.innerHTML = `
                <div class="bubble">
                    <div class="sender-name">${escapeHtml(msg.sender)}</div>
                    ${attachmentsHtml}
                    ${textHtml}
                    ${transHtml}
                    <div class="msg-meta">${escapeHtml(msg.timestamp)}</div>
                </div>
            `;
            rowWrapper.appendChild(msgRow);
            container.appendChild(rowWrapper);
        });
    }

    function activateAudio(uid, url) {
        document.getElementById('wrap_' + uid).innerHTML = `<audio controls autoplay src="${url}"></audio>`;
    }
    function activateVideo(uid, url) {
        document.getElementById('wrap_' + uid).innerHTML = `<video controls autoplay src="${url}"></video>`;
    }

    function renderInfoPanel(chat) {
        const infoEl = document.getElementById('infoBodyContent');
        let metaHtml = '';
        for (const [key, val] of Object.entries(chat.metadata)) {
            if (key.toLowerCase() === 'uczestnicy' || key.toLowerCase() === 'participants') continue;
            metaHtml += `<div class="info-item"><span class="info-label">${escapeHtml(key)}</span><span style="font-size:12.5px;">${escapeHtml(val)}</span></div>`;
        }
        infoEl.innerHTML = `
            ${metaHtml}
            <div class="info-item"><span class="info-label">Liczba wiadomości</span><span style="font-size:12.5px;">${chat.msg_count}</span></div>
        `;
    }

    function requestTranslation(mode) {
        if (activeChatIndex === -1) return;
        const choiceSelect = document.getElementById('transModelChoice');
        if (!choiceSelect.value) {
            alert('Wybierz poprawną ścieżkę tłumaczenia!');
            return;
        }
        const planStepsJson = choiceSelect.value;
        
        let targetMsgIds = [];
        const chat = CHATS[activeChatIndex];

        if (mode === 'selected') {
            const checkboxes = document.querySelectorAll('.msg-checkbox:checked');
            if (checkboxes.length === 0) {
                alert('Zaznacz przynajmniej jedną wiadomość do przetłumaczenia!');
                return;
            }
            targetMsgIds = Array.from(checkboxes).map(cb => cb.dataset.msgId);
        } else {
            targetMsgIds = chat.messages.filter(m => !m.is_system && m.text).map(m => m.msg_id);
        }

        document.getElementById('loadingOverlay').classList.add('active');

        setTimeout(() => {
            if (pyBridge && typeof pyBridge.translate_messages === 'function') {
                pyBridge.translate_messages(activeChatIndex, JSON.stringify(targetMsgIds), planStepsJson);
            } else {
                alert("Błąd połączenia z aplikacją Python. Spróbuj załadować czat ponownie.");
                document.getElementById('loadingOverlay').classList.remove('active');
            }
        }, 50);
    }

    function saveTranslations() {
        if (activeChatIndex === -1) return;
        if (pyBridge && typeof pyBridge.save_translations === 'function') {
            pyBridge.save_translations(activeChatIndex);
        } else {
            alert("Błąd połączenia z aplikacją Python.");
        }
    }

    function markTranslationsSaved() {
        const badge = document.getElementById('savedBadge');
        badge.textContent = '✓ Tłumaczenia zapisane';
        badge.style.display = 'inline-block';
    }

    function updateChatMessages(updatedChatJson) {
        const updatedChat = JSON.parse(updatedChatJson);
        CHATS[activeChatIndex] = updatedChat;
        renderMessages(updatedChat);
        document.getElementById('loadingOverlay').classList.remove('active');
    }

    function openReportModal() {
        if (activeChatIndex === -1) {
            alert('Brak wybranego czatu.');
            return;
        }
        document.getElementById('reportModal').classList.add('open');
    }

    function closeReportModal() {
        document.getElementById('reportModal').classList.remove('open');
    }

    function browseReportDir() {
        if (pyBridge && typeof pyBridge.browse_directory === 'function') {
            pyBridge.browse_directory();
        }
    }

    function setReportDir(path) {
        if (path) {
            document.getElementById('repDirPath').value = path;
        }
    }

    function submitReportModal() {
        if (activeChatIndex === -1) return;
        const dirName = document.getElementById('repDirName').value.trim();
        const fileName = document.getElementById('repFileName').value.trim();
        const dirPath = document.getElementById('repDirPath').value.trim();
        const isHtml = document.getElementById('repFormatHtml').checked;
        const isPdf = document.getElementById('repFormatPdf').checked;
        const includeAtt = document.getElementById('repIncludeAttachments').checked;

        if (!fileName) {
            alert('Podaj nazwę pliku raportu.');
            return;
        }
        if (!dirPath) {
            alert('Wybierz miejsce zapisania raportu.');
            return;
        }
        if (!isHtml && !isPdf) {
            alert('Wybierz przynajmniej jeden format raportu (HTML lub PDF).');
            return;
        }

        const config = {
            chat_index: activeChatIndex,
            dir_name: dirName || "raport",
            file_name: fileName,
            dir_path: dirPath,
            format_html: isHtml,
            format_pdf: isPdf,
            include_attachments: includeAtt
        };

        closeReportModal();

        if (pyBridge && typeof pyBridge.generate_custom_report === 'function') {
            pyBridge.generate_custom_report(JSON.stringify(config), JSON.stringify(CHATS[activeChatIndex]));
        }
    }

    function openLightbox(url) {
        document.getElementById('lightboxImg').src = url;
        document.getElementById('lightbox').classList.add('open');
    }
    function closeLightbox(e) {
        if (e.target.id === 'lightbox') forceCloseLightbox();
    }
    function forceCloseLightbox() {
        document.getElementById('lightbox').classList.remove('open');
        document.getElementById('lightboxImg').src = '';
    }
    function escapeHtml(str) {
        if (!str) return '';
        return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#039;');
    }

    init();
</script>
</body>
</html>"""

        html_content = html_template.replace("__SOURCE_OPTIONS__", source_options)
        html_content = html_content.replace("__TARGET_OPTIONS__", target_options)
        html_content = html_content.replace("__CHATS_JSON__", chats_json)
        html_content = html_content.replace("__MODELS_INFO_JSON__", models_info_json)
        
        return html_content


class PyBridge(QObject):
    def __init__(self, app_window):
        super().__init__()
        self.app_window = app_window

    @pyqtSlot()
    def browse_directory(self):
        self.app_window.browse_report_directory()

    @pyqtSlot(str, str)
    def generate_custom_report(self, config_json_str, chat_json_str):
        self.app_window.export_custom_report(config_json_str, chat_json_str)

    @pyqtSlot(int, str, str)
    def translate_messages(self, chat_index, msg_ids_json, plan_steps_json):
        self.app_window.perform_translation(chat_index, msg_ids_json, plan_steps_json)

    @pyqtSlot(int)
    def save_translations(self, chat_index):
        self.app_window.save_chat_translations(chat_index)


class WhatsAppViewerApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Analizator Czatu z Tłumaczeniem i Raportami")
        self.resize(1300, 880)
        self.temp_dir = None
        self.is_zip_source = False
        self.current_chats = []

        # Inicjalizacja QWebChannel raz dla całej instancji okna
        self.bridge = PyBridge(self)
        self.channel = QWebChannel()
        self.channel.registerObject('pyBridge', self.bridge)

        self._setup_ui()

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        toolbar = QWidget()
        toolbar.setStyleSheet("background-color: #008069; color: white;")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(14, 8, 14, 8)

        btn_style = """
            QPushButton {
                background-color: #ffffff;
                color: #008069;
                font-weight: bold;
                border: none;
                border-radius: 6px;
                padding: 6px 14px;
            }
            QPushButton:hover { background-color: #e7f8f3; }
        """

        self.btn_open_dir = QPushButton("📁 Otwórz katalog")
        self.btn_open_dir.setStyleSheet(btn_style)
        self.btn_open_dir.clicked.connect(self.open_directory)

        self.btn_open_zip = QPushButton("📦 Otwórz plik ZIP")
        self.btn_open_zip.setStyleSheet(btn_style)
        self.btn_open_zip.clicked.connect(self.open_zip)

        self.lbl_path = QLabel("Nie wybrano źródła danych")
        self.lbl_path.setStyleSheet("color: #e7f8f3; font-size: 13px; margin-left: 10px;")

        toolbar_layout.addWidget(self.btn_open_dir)
        toolbar_layout.addWidget(self.btn_open_zip)
        toolbar_layout.addWidget(self.lbl_path, 1)

        main_layout.addWidget(toolbar)

        self.web_view = QWebEngineView()
        settings = self.web_view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)

        # Przypisanie sygnału ładowania strony gwarantujące poprawne działanie tłumaczeń przy ponownym wczytywaniu
        self.web_view.loadFinished.connect(self._on_load_finished)

        main_layout.addWidget(self.web_view, 1)
        self.initial_load()

    def _on_load_finished(self, ok):
        if ok:
            # Ponowne powiązanie kanału z nowo załadowaną stroną
            self.web_view.page().setWebChannel(self.channel)
            print("[DEBUG PYTHON] QWebChannel został pomyślnie przypisany do strony.")

    def initial_load(self):
        models_info = ModelScanner.get_models_info()
        self.web_view.setHtml(HTMLGenerator.build_html([], models_info))

    def _cleanup_temp(self):
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None

    def open_directory(self):
        folder = QFileDialog.getExistingDirectory(self, "Wybierz katalog czatu lub katalog główny")
        if folder:
            self._cleanup_temp()
            self.is_zip_source = False
            self.lbl_path.setText(f"Źródło: {folder}")
            self.load_source(folder)

    def open_zip(self):
        zip_path, _ = QFileDialog.getOpenFileName(self, "Wybierz archiwum ZIP", "", "Archiwa ZIP (*.zip)")
        if zip_path:
            self._cleanup_temp()
            self.is_zip_source = True
            self.temp_dir = tempfile.mkdtemp(prefix="chat_viewer_")
            try:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(self.temp_dir)
                self.lbl_path.setText(f"Źródło (ZIP): {zip_path}")
                self.load_source(self.temp_dir)
            except Exception as e:
                QMessageBox.critical(self, "Błąd", f"Nie udało się otworzyć archiwum:\n{e}")

    def load_source(self, target_dir: str):
        chats = ChatParser.find_chats(target_dir)
        self.current_chats = chats
        if not chats:
            QMessageBox.warning(self, "Brak konwersacji", "W wybranej lokalizacji nie odnaleziono pliku chat-0.txt.")
            return

        models_info = ModelScanner.get_models_info()
        html_content = HTMLGenerator.build_html(chats, models_info)
        
        if not self.temp_dir:
            self.temp_dir = tempfile.mkdtemp(prefix="chat_html_")
        index_html_path = Path(self.temp_dir) / "viewer_ui.html"
        index_html_path.write_text(html_content, encoding="utf-8")

        self.web_view.load(QUrl.fromLocalFile(str(index_html_path.resolve())))

    def browse_report_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Wybierz katalog zapisu raportu")
        if dir_path:
            safe_path = dir_path.replace("\\", "/")
            self.web_view.page().runJavaScript(f"setReportDir('{safe_path}');")

    def perform_translation(self, chat_index: int, msg_ids_json: str, plan_steps_json: str):
        if chat_index < 0 or chat_index >= len(self.current_chats):
            return
        
        try:
            msg_ids = json.loads(msg_ids_json)
            plan_steps = json.loads(plan_steps_json)
        except Exception as e:
            print(f"[DEBUG PYTHON] Błąd parsowania żądania tłumaczenia: {e}")
            return

        chat = self.current_chats[chat_index]
        models_info = ModelScanner.get_models_info()
        
        processed = 0
        for msg in chat["messages"]:
            if msg["msg_id"] in msg_ids and not msg["is_system"] and msg["text"]:
                msg["translated_text"] = TranslatorEngine.translate_with_plan(msg["text"], plan_steps, models_info)
                processed += 1
                if processed % 2 == 0:
                    QApplication.processEvents()

        updated_json = json.dumps(chat, ensure_ascii=False)
        safe_json = json.dumps(updated_json)
        self.web_view.page().runJavaScript(f"updateChatMessages({safe_json});")

    def save_chat_translations(self, chat_index: int):
        if chat_index < 0 or chat_index >= len(self.current_chats):
            return

        chat = self.current_chats[chat_index]
        translations_map = {
            msg["msg_id"]: msg["translated_text"]
            for msg in chat["messages"]
            if msg.get("translated_text")
        }

        if not translations_map:
            QMessageBox.information(self, "Brak tłumaczeń", "Brak przetłumaczonych wiadomości do zapisania.")
            return

        folder_path = chat.get("folder_path")
        
        if self.is_zip_source or not folder_path or not os.path.exists(folder_path):
            selected_dir = QFileDialog.getExistingDirectory(
                self, "Wybierz katalog czatu do zapisu pliku translations.json"
            )
            if not selected_dir:
                return
            target_file = Path(selected_dir) / "translations.json"
        else:
            target_file = Path(folder_path) / "translations.json"

        try:
            with open(target_file, "w", encoding="utf-8") as f:
                json.dump(translations_map, f, ensure_ascii=False, indent=2)
            self.web_view.page().runJavaScript("markTranslationsSaved();")
            QMessageBox.information(
                self,
                "Zapisano",
                f"Tłumaczenia ({len(translations_map)} szt.) zostały zapisane w:\n{target_file}"
            )
        except Exception as e:
            QMessageBox.critical(self, "Błąd zapisu", f"Nie udało się zapisać pliku tłumaczeń:\n{e}")

    def _generate_messages_html(self, chat_data: dict, include_attachments: bool, is_pdf: bool) -> str:
        messages_html = ""
        for msg in chat_data.get("messages", []):
            if msg.get("is_system"):
                messages_html += f'<div style="align-self: center; background-color: #e2e5e9; color: #4a5568; font-size: 12.5px; padding: 7px 14px; border-radius: 10px; margin: 8px auto; max-width: 75%; text-align: center;"><div>{html.escape(msg.get("text", ""))}</div><span style="font-size:10px; color:#718096;">{html.escape(msg.get("timestamp",""))}</span></div>'
            else:
                is_owner = msg.get("is_owner", False)
                align_style = "margin-left: auto;" if is_owner else "margin-right: auto;"
                bubble_bg = "#d9fdd3" if is_owner else "#ffffff"
                
                attachments_html = ""
                if include_attachments:
                    for att in msg.get("attachments", []):
                        if att.get("exists"):
                            target_url = att.get("url") # dla PDF oraz HTML bez kopiowania lub jako bazowy URL
                            if not is_pdf and att.get("copied_url"):
                                target_url = att.get("copied_url")

                            if att.get("type") == "image":
                                attachments_html += f'<div style="margin: 4px 0 6px 0;"><img style="max-width: 260px; max-height: 260px; border-radius: 8px; display: block;" src="{target_url}"></div>'
                            else:
                                attachments_html += f'<div style="margin: 4px 0 6px 0;"><a href="{target_url}" style="padding:6px 10px; background:rgba(0,0,0,0.05); border-radius:6px; text-decoration:none; color:#111b21; font-size:12px;">📄 {html.escape(att.get("name",""))}</a></div>'
                        else:
                            attachments_html += f'<div style="margin: 4px 0 6px 0; font-size:12px; color:#c53030;">⚠️ Brak pliku: {html.escape(att.get("name",""))}</div>'

                text_content = html.escape(msg.get("text", ""))
                trans_content = msg.get("translated_text", "")
                
                trans_html = ""
                if trans_content:
                    trans_html = f'<div style="margin-top: 6px; padding-top: 6px; border-top: 1px dashed rgba(0,0,0,0.15); font-size: 13.5px; color: #0d47a1; font-style: italic;">🌐 {html.escape(trans_content)}</div>'

                messages_html += f"""
                <div style="display: flex; flex-direction: column; max-width: 74%; margin-bottom: 10px; {align_style}">
                    <div style="background-color: {bubble_bg}; padding: 8px 12px; border-radius: 10px; box-shadow: 0 1px 2px rgba(0,0,0,0.1); word-wrap: break-word;">
                        <div style="font-size: 12px; font-weight: 700; color: #006655; margin-bottom: 4px;">{html.escape(msg.get("sender", ""))}</div>
                        {attachments_html}
                        <div style="font-size: 14px; line-height: 1.42; white-space: pre-wrap;">{text_content}</div>
                        {trans_html}
                        <div style="font-size: 11px; color: #667781; text-align: right; margin-top: 4px;">{html.escape(msg.get("timestamp", ""))}</div>
                    </div>
                </div>"""
        return messages_html

    def export_custom_report(self, config_json_str: str, chat_json_str: str):
        try:
            config = json.loads(config_json_str)
            chat_data = json.loads(chat_json_str)
        except Exception as e:
            QMessageBox.critical(self, "Błąd", f"Nie udało się przetworzyć danych konfiguracji raportu:\n{e}")
            return

        base_dir = Path(config["dir_path"]) / config["dir_name"]
        try:
            base_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            QMessageBox.critical(self, "Błąd", f"Nie można utworzyć katalogu raportu:\n{e}")
            return

        include_att = config["include_attachments"]
        att_subfolder_name = f"{config['file_name']}_attachments"
        att_dest_dir = base_dir / att_subfolder_name

        # Przygotowanie folderu załączników wyłącznie dla HTML, jeśli zaznaczono opcję
        if config["format_html"] and include_att:
            att_dest_dir.mkdir(parents=True, exist_ok=True)
            for msg in chat_data.get("messages", []):
                for att in msg.get("attachments", []):
                    src_path = att.get("path")
                    if src_path and os.path.exists(src_path):
                        filename = os.path.basename(src_path)
                        dest_file = att_dest_dir / filename
                        try:
                            shutil.copy2(src_path, dest_file)
                            att["copied_url"] = f"{att_subfolder_name}/{filename}"
                        except Exception as ex:
                            print(f"[DEBUG] Błąd kopiowania załącznika {filename}: {ex}")

        meta_items = ""
        for k, v in chat_data.get("metadata", {}).items():
            meta_items += f"<div><strong>{html.escape(k)}:</strong> {html.escape(v)}</div>"

        created_files = []

        # 1. Generowanie HTML
        if config["format_html"]:
            html_messages_html = self._generate_messages_html(chat_data, include_attachments=include_att, is_pdf=False)
            html_report_content = f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<title>Raport z konwersacji: {chat_data.get('folder_name', '')}</title>
<style>
    body {{ background-color: #efeae2; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; padding: 20px; color: #111b21; }}
    h1 {{ color: #008069; font-size: 20px; margin-bottom: 10px; }}
    .meta {{ background: #f8f9fa; padding: 12px; border-radius: 8px; margin-bottom: 20px; border: 1px solid #dce1e7; font-size: 13px; }}
    .messages-wrapper {{ display: flex; flex-direction: column; gap: 10px; }}
</style>
</head>
<body>
    <h1>Raport z konwersacji</h1>
    <div class="meta">
        <div><strong>Katalog:</strong> {chat_data.get('folder_name', '')}</div>
        <div><strong>Tytuł / Uczestnicy:</strong> {chat_data.get('title', '')}</div>
        <div><strong>Liczba wiadomości:</strong> {chat_data.get('msg_count', 0)}</div>
        {meta_items}
    </div>
    <div class="messages-wrapper">
        {html_messages_html}
    </div>
</body>
</html>"""
            html_file_path = base_dir / f"{config['file_name']}.html"
            try:
                html_file_path.write_text(html_report_content, encoding="utf-8")
                created_files.append(str(html_file_path))
            except Exception as e:
                print(f"[DEBUG] Błąd zapisu HTML: {e}")

        # 2. Generowanie PDF
        if config["format_pdf"]:
            pdf_messages_html = self._generate_messages_html(chat_data, include_attachments=include_att, is_pdf=True)
            pdf_report_content = f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<title>Raport z konwersacji: {chat_data.get('folder_name', '')}</title>
<style>
    body {{ background-color: #efeae2; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; padding: 20px; color: #111b21; }}
    h1 {{ color: #008069; font-size: 20px; margin-bottom: 10px; }}
    .meta {{ background: #f8f9fa; padding: 12px; border-radius: 8px; margin-bottom: 20px; border: 1px solid #dce1e7; font-size: 13px; }}
    .messages-wrapper {{ display: flex; flex-direction: column; gap: 10px; }}
</style>
</head>
<body>
    <h1>Raport z konwersacji</h1>
    <div class="meta">
        <div><strong>Katalog:</strong> {chat_data.get('folder_name', '')}</div>
        <div><strong>Tytuł / Uczestnicy:</strong> {chat_data.get('title', '')}</div>
        <div><strong>Liczba wiadomości:</strong> {chat_data.get('msg_count', 0)}</div>
        {meta_items}
    </div>
    <div class="messages-wrapper">
        {pdf_messages_html}
    </div>
</body>
</html>"""

            pdf_file_path = base_dir / f"{config['file_name']}.pdf"
            temp_html_for_pdf = Path(self.temp_dir) / "report_pdf_temp.html"
            temp_html_for_pdf.write_text(pdf_report_content, encoding="utf-8")

            self.pdf_web_view = QWebEngineView()
            self.pdf_web_view.load(QUrl.fromLocalFile(str(temp_html_for_pdf.resolve())))
            
            def trigger_pdf_print():
                self.pdf_web_view.page().printToPdf(str(pdf_file_path.resolve()))
                created_files.append(str(pdf_file_path))
                QMessageBox.information(
                    self, 
                    "Sukces", 
                    f"Raport został pomyślnie wygenerowany w katalogu:\n{base_dir}\n\nUtworzone pliki:\n" + "\n".join(created_files)
                )

            QTimer.singleShot(1200, trigger_pdf_print)
        else:
            if created_files:
                QMessageBox.information(
                    self, 
                    "Sukces", 
                    f"Raport został pomyślnie wygenerowany w katalogu:\n{base_dir}\n\nUtworzone pliki:\n" + "\n".join(created_files)
                )

    def closeEvent(self, event):
        self._cleanup_temp()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = WhatsAppViewerApp()
    window.show()
    sys.exit(app.exec())