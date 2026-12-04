"use strict";

// 鈹€鈹€鈹€ State 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
let ws = null;
let myDeviceId = null;
let pendingDelete = false;
let isHost = false;
let initialPairCode = new URLSearchParams(location.hash.slice(1)).get("pair") || "";
if (initialPairCode) history.replaceState(null, "", location.pathname + location.search);
let devices = {};
let allHistory = [];
let selectedDeviceId = "all";
const QQ_INBOX = "qq-inbox";
let qqDraft = "";
let lanDraft = "";
let pendingQQText = "";
let selectedDate = null;
let searchQuery = "";
let calendarView = "day";
let calendarDate = new Date();
let fileFilter = "all";
let fileSortBy = "time";
let fileSortDir = "desc";
let selectMode = false;
let selectedMessages = new Set();
const attachmentDrafts = new Map();
const attachmentReads = new Map();
let uploadQueue = Promise.resolve();
let filePickerTarget = "all";
let folderPickerTarget = "all";

// 鈹€鈹€鈹€ DOM 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
const $ = (s) => document.querySelector(s);
const deviceTabsEl   = $("#deviceTabs");
const sidebarEl      = $("#sidebar");
const sidebarToggle  = $("#sidebarToggle");
const sidebarShow    = $("#sidebarShow");
const sidebarScrim   = $("#sidebarScrim");
const compactLayout  = matchMedia("(max-width: 839px)");
const searchInput    = $("#searchInput");
const calendarEl     = $("#calendarContainer");
const fileOrgEl      = $("#fileOrganizer");
const chatMessages   = $("#chatMessages");
const msgInput       = $("#msgInput");
const sendBtn        = $("#sendBtn");
const fileBtn        = $("#fileBtn");
const fileInput      = $("#fileInput");
const folderBtn      = $("#folderBtn");
const folderInput    = $("#folderInput");
const attachmentDraft = $("#attachmentDraft");
const attachmentList = $("#attachmentList");
const attachmentStatus = $("#attachmentStatus");
const fileDropOverlay = $("#fileDropOverlay");
const emojiBtn       = $("#emojiBtn");
const emojiPicker    = $("#emojiPicker");
const toastEl        = $("#toast");
const selectBtn          = $("#selectBtn");
const selectActionBar    = $("#selectActionBar");
const selectCountEl      = $("#selectCount");
const selectAllBtn       = $("#selectAllBtn");
const copySelectedBtn    = $("#copySelectedBtn");
const downloadSelectedBtn = $("#downloadSelectedBtn");
const deleteSelectedBtn  = $("#deleteSelectedBtn");
const chatComposer       = $(".chat-composer");

// 鈹€鈹€鈹€ Helpers 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
function showToast(text, ms) {
  ms = ms || 2500;
  toastEl.textContent = text;
  toastEl.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(function() { toastEl.classList.add("hidden"); }, ms);
}
function formatSize(b) { if (!b) return ""; if (b < 1024) return b + " B"; if (b < 1048576) return (b / 1024).toFixed(1) + " KB"; if (b < 1073741824) return (b / 1048576).toFixed(1) + " MB"; return (b / 1073741824).toFixed(2) + " GB"; }
function formatTime(iso) { var d = new Date(iso); var h = String(d.getHours()).padStart(2, "0"), m = String(d.getMinutes()).padStart(2, "0"); var now = new Date(); if (d.toDateString() === now.toDateString()) return h + ":" + m; return (d.getMonth() + 1) + "/" + d.getDate() + " " + h + ":" + m; }
function formatTimeShort(iso) { if (!iso) return ""; var d = new Date(iso); var h = String(d.getHours()).padStart(2, "0"), m = String(d.getMinutes()).padStart(2, "0"); if (d.toDateString() === new Date().toDateString()) return h + ":" + m; return (d.getMonth() + 1) + "/" + d.getDate(); }
function dateKey(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
function sameDay(a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate(); }


// --- File type helpers ---
var FILE_EXT_MAP = {
  pdf: "doc", doc: "doc", docx: "doc", xls: "doc", xlsx: "doc", ppt: "doc", pptx: "doc",
  txt: "doc", rtf: "doc", csv: "doc", md: "doc", epub: "doc",
  jpg: "img", jpeg: "img", png: "img", gif: "img", bmp: "img", svg: "img",
  webp: "img", ico: "img", tiff: "img", heic: "img",
  mp4: "video", avi: "video", mkv: "video", mov: "video", wmv: "video",
  flv: "video", webm: "video", m4v: "video",
  mp3: "music", wav: "music", flac: "music", aac: "music", ogg: "music",
  wma: "music", m4a: "music",
  zip: "archive", rar: "archive", "7z": "archive", tar: "archive",
  gz: "archive", bz2: "archive", xz: "archive",
  exe: "installer", msi: "installer", dmg: "installer", apk: "installer",
  deb: "installer", rpm: "installer", pkg: "installer"
};
var FILE_CAT_ORDER = ["all", "doc", "img", "video", "music", "archive", "installer", "other"];
var FILE_CAT_LABELS = { all: "\u5168\u90E8", doc: "\u6587\u6863", img: "\u56FE\u7247", video: "\u89C6\u9891", music: "\u97F3\u4E50", archive: "\u538B\u7F29\u5305", installer: "\u5B89\u88C5\u5305", other: "\u5176\u4ED6" };
var FILE_CAT_ICONS = { doc: "description", img: "image", video: "movie", music: "music_note", archive: "folder_zip", installer: "rocket_launch", other: "insert_drive_file" };
var FILE_SORT_LABELS = { time: "\u65F6\u95F4", name: "\u6587\u4EF6\u540D", size: "\u5927\u5C0F" };

function getFileType(filename) {
  if (!filename) return "other";
  var ext = filename.split(".").pop().toLowerCase();
  return FILE_EXT_MAP[ext] || "other";
}

// 鈹€鈹€鈹€ Emoji list 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
var EMOJIS = [
  "\u{1F600}","\u{1F603}","\u{1F604}","\u{1F601}","\u{1F606}","\u{1F605}","\u{1F923}","\u{1F602}","\u{1F642}","\u{1F643}",
  "\u{1F609}","\u{1F60A}","\u{1F607}","\u{1F970}","\u{1F60D}","\u{1F929}","\u{1F618}","\u{1F617}","\u{1F61A}","\u{1F619}",
  "\u{1F972}","\u{1F60B}","\u{1F61B}","\u{1F61C}","\u{1F92A}","\u{1F911}","\u{1F917}","\u{1F92D}","\u{1F92B}","\u{1F914}",
  "\u{1F910}","\u{1F928}","\u{1F610}","\u{1F611}","\u{1F636}","\u{1F60F}","\u{1F612}","\u{1F644}","\u{1F62C}","\u{1F925}",
  "\u{1F60C}","\u{1F614}","\u{1F62A}","\u{1F924}","\u{1F634}","\u{1F637}","\u{1F912}","\u{1F915}","\u{1F922}","\u{1F92E}",
  "\u{1F927}","\u{1F975}","\u{1F976}","\u{1F973}","\u{1F635}","\u{1F92F}","\u{1F920}","\u{1F978}","\u{1F60E}","\u{1F913}",
  "\u{1F9D0}","\u{1F615}","\u{2639}","\u{1F62F}","\u{1F626}","\u{1F627}","\u{1F628}","\u{1F630}","\u{1F625}","\u{1F622}",
  "\u{1F62D}","\u{1F631}","\u{1F616}","\u{1F623}","\u{1F61E}","\u{1F624}","\u{1F62B}","\u{1F971}","\u{1F621}","\u{1F620}",
  "\u{1F92C}","\u{1F44D}","\u{1F44E}","\u{1F44A}","\u{270A}","\u{1F91B}","\u{1F91C}","\u{1F91F}","\u{270C}","\u{1F918}",
  "\u{1F90F}","\u{1F90C}","\u{1F9BE}","\u{1F448}","\u{1F449}","\u{1F446}","\u{1F447}","\u{261D}","\u{270B}","\u{1F91A}",
  "\u{1F590}","\u{1F44B}","\u{1F919}","\u{1F4AA}","\u{1F64F}","\u{2764}","\u{1F9E1}","\u{1F49B}","\u{1F499}","\u{1F49C}",
  "\u{1F5A4}","\u{1F90D}","\u{1F498}","\u{1F49D}","\u{1F496}","\u{1F497}","\u{1F493}","\u{1F49E}","\u{1F495}","\u{1F49F}",
  "\u{1F525}","\u{2B50}","\u{1F31F}","\u{2728}","\u{1F4AB}","\u{1F389}","\u{1F38A}","\u{1F388}","\u{1F3C6}","\u{1F3AF}",
  "\u{1F3AE}","\u{1F3B5}","\u{1F3B6}","\u{1F4F7}","\u{2708}","\u{1F680}","\u{1F3E0}","\u{1F4BB}","\u{1F4F1}","\u{231A}",
  "\u{2615}","\u{1F355}","\u{1F354}","\u{1F382}","\u{1F370}","\u{1F369}","\u{1F36A}","\u{1F36B}","\u{1F36C}","\u{1F36D}",
  "\u{1F37F}","\u{1F37B}","\u{1F377}","\u{1F490}","\u{1F338}","\u{1F33B}","\u{1F337}","\u{1F339}","\u{1F331}","\u{1F33F}",
  "\u{1F342}","\u{1F341}","\u{1F334}","\u{1F335}","\u{1F33E}","\u{1F436}","\u{1F431}","\u{1F42D}","\u{1F439}","\u{1F430}",
  "\u{1F98A}","\u{1F43B}","\u{1F428}","\u{1F42F}","\u{1F981}","\u{1F42E}","\u{1F437}","\u{1F438}","\u{1F435}","\u{1F412}",
  "\u{1F648}","\u{1F649}","\u{1F64A}","\u{1F43C}","\u{1F414}","\u{1F427}","\u{1F985}","\u{1F41D}","\u{1F98B}","\u{1F422}",
  "\u{1F40D}","\u{1F997}","\u{1F41F}","\u{1F42C}","\u{1F433}","\u{1F40B}","\u{1F988}","\u{2600}","\u{1F319}","\u{26A1}",
  "\u{1F308}","\u{1F30A}","\u{1F4A4}","\u{1F4A2}","\u{1F4AC}"
];

// 鈹€鈹€鈹€ Connect 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

// --- Lightbox ---
function node(tag, className, text) {
  var element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function iconNode(name, className) {
  var symbols = { devices_all: "devices", phone_android: "phone_iphone" };
  var ns = "http://www.w3.org/2000/svg";
  var icon = document.createElementNS(ns, "svg");
  var use = document.createElementNS(ns, "use");
  icon.setAttribute("class", "icon" + (className ? " " + className : ""));
  icon.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "/static/icons.svg#" + (symbols[name] || name || "devices"));
  icon.appendChild(use);
  return icon;
}

function iconButton(name, label, className) {
  var button = node("button", "icon-btn" + (className ? " " + className : ""));
  button.type = "button";
  button.title = label;
  button.setAttribute("aria-label", label);
  button.appendChild(iconNode(name));
  return button;
}

function fileUrl(message, preview) {
  return "/api/" + (preview ? "file/" : "download/") + encodeURIComponent(message.id);
}

function downloadLink(message, className) {
  var link = node("a", className);
  link.href = fileUrl(message, false);
  link.download = message.filename || "";
  link.title = message.folder_name ? "下载 ZIP · " + message.filename : message.filename || "下载文件";
  return link;
}

function openLightbox(src, filename) {
  if (selectMode) return;
  var overlay = node("dialog", "lightbox-overlay");
  overlay.setAttribute("aria-label", "图片预览");
  var image = node("img");
  image.src = src;
  image.alt = filename;
  var close = iconButton("close", "关闭预览");
  close.addEventListener("click", function() { overlay.close(); });
  overlay.append(image, close);
  overlay.addEventListener("click", function(event) {
    if (event.target === overlay) overlay.close();
  });
  overlay.addEventListener("close", function() { overlay.remove(); });
  document.body.appendChild(overlay);
  overlay.showModal();
}

const pairingScreen = $("#pairingScreen");
const pairingForm = $("#pairingForm");
const pairingCode = $("#pairingCode");
const pairingError = $("#pairingError");

function showPairingScreen(visible) {
  pairingScreen.hidden = !visible;
  $("#app").inert = visible;
}

function setConnectionStatus(text, online) {
  const status = $("#connectionStatus");
  status.textContent = text;
  status.classList.toggle("online", online);
}

async function connect(code) {
  try {
    var response = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code: code || "",
        legacy_id: localStorage.getItem("lan-transfer-token") || ""
      })
    });
    if (response.status === 403) {
      showPairingScreen(true);
      pairingError.textContent = code ? "配对码无效或已过期，请在主机上重新打开二维码。" : "";
      pairingCode.focus();
      return;
    }
    if (!response.ok) throw new Error("Session unavailable");
    showPairingScreen(false);
    var proto = location.protocol === "https:" ? "wss:" : "ws:";
    var connection = new WebSocket(proto + "//" + location.host + "/ws");
    ws = connection;
    connection.onmessage = function(ev) {
      try { handleServerMessage(JSON.parse(ev.data)); } catch (err) { console.error("WS message error:", err); }
    };
    connection.onclose = function() {
      if (ws !== connection) return;
      ws = null;
      myDeviceId = null;
      setConnectionStatus("正在重新连接", false);
      if (pendingDelete) showToast("连接中断，正在重新同步删除结果");
      pendingDelete = false;
      if (pendingQQText) showToast("连接中断，请先在手机 QQ 确认消息是否送达");
      pendingQQText = "";
      renderSelectBar();
      renderAttachments();
      setTimeout(connect, 2000);
    };
  } catch (error) {
    if (code) {
      showPairingScreen(true);
      pairingError.textContent = "连接失败，请确认主机正在运行后重试。";
    } else {
      setTimeout(connect, 2000);
    }
  }
}

pairingForm.addEventListener("submit", async function(event) {
  event.preventDefault();
  var button = pairingForm.querySelector("button");
  button.disabled = true;
  try {
    await connect(pairingCode.value.trim());
  } finally {
    button.disabled = false;
  }
});

function readyToSend() {
  return myDeviceId && ws && ws.readyState === WebSocket.OPEN;
}

function selectConversation(target) {
  if (selectedDeviceId !== QQ_INBOX && target === QQ_INBOX) {
    lanDraft = msgInput.value;
    msgInput.value = qqDraft;
  } else if (selectedDeviceId === QQ_INBOX && target !== QQ_INBOX) {
    qqDraft = msgInput.value;
    msgInput.value = lanDraft;
  }
  selectedDeviceId = target;
}

function canSendQQ() {
  const inbox = devices[QQ_INBOX];
  return readyToSend() && inbox && inbox.enabled && inbox.online && !inbox.pair_code;
}

function handleServerMessage(data) {
  switch (data.action) {
    case "registered":
      myDeviceId = data.device_id;
      setConnectionStatus("局域网已连接", true);
      isHost = data.host;
      $("#qqSetupBtn").hidden = !isHost;
      localStorage.removeItem("lan-transfer-token");
      devices = {};
      data.devices.forEach(function(d) { devices[d.id] = d; });
      allHistory = data.history || [];
      var visibleIds = new Set(allHistory.map(function(item) { return item.id; }));
      selectedMessages = new Set(Array.from(selectedMessages).filter(function(id) { return visibleIds.has(id); }));
      if (selectedDeviceId !== "all" && !devices[selectedDeviceId]) selectConversation("all");
      attachmentDrafts.forEach(function(_, target) {
        if (target !== "all" && !devices[target]) discardAttachmentDraft(target);
      });
      renderDeviceTabs();
      renderCalendar();
      renderFileOrganizer();
      renderChat();
      renderAttachments();
      renderQQSetup();
      break;
    case "device_update":
      devices[data.device.id] = data.device;
      renderDeviceTabs();
      if (data.device.id === QQ_INBOX) {
        if (selectedDeviceId === QQ_INBOX) renderAttachments();
        renderQQSetup();
      }
      break;
    case "new_message":
      if (allHistory.some(function(item) { return item.id === data.message.id; })) break;
      allHistory.push(data.message);
      renderDeviceTabs();
      renderCalendar();
      renderFileOrganizer();
      renderChat();
      break;
    case "device_deleted":
      delete devices[data.device_id];
      discardAttachmentDraft(data.device_id);
      if (selectedDeviceId === data.device_id) { selectConversation("all"); renderChat(); }
      renderDeviceTabs();
      renderAttachments();
      break;
    case "delete_confirmed":
      pendingDelete = false;
      selectedMessages.clear();
      if (selectMode) toggleSelectMode();
      renderSelectBar();
      showToast("已删除 " + data.ids.length + " 项");
      break;
    case "qq_text_sent":
      if (selectedDeviceId === QQ_INBOX) {
        if (msgInput.value.trim() === pendingQQText) msgInput.value = "";
      } else if (qqDraft.trim() === pendingQQText) {
        qqDraft = "";
      }
      pendingQQText = "";
      renderAttachments();
      if (!data.saved) showToast("QQ 已收到消息，但电脑未能保存发送记录");
      break;
    case "error":
      if (data.request === "delete_messages") {
        pendingDelete = false;
        renderSelectBar();
      }
      if (data.request === "send_qq_text") {
        pendingQQText = "";
        renderAttachments();
      }
      showToast(data.message);
      break;
    case "messages_deleted":
      var delIds = new Set(data.ids || []);
      allHistory = allHistory.filter(function(m) { return !delIds.has(m.id); });
      delIds.forEach(function(id) { selectedMessages.delete(id); });
      renderChat();
      renderFileOrganizer();
      renderCalendar();
      renderSelectBar();
      break;
  }
}

// 鈹€鈹€鈹€ Device tabs 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
function renderDeviceTabs() {
  var focused = document.activeElement;
  var focusedId = deviceTabsEl.contains(focused) && (focused.dataset.id || focused.dataset.delid);
  var wasRemoving = focused.classList.contains("tab-delete");
  var restoreFocus = null;

  function appendTab(parent, device) {
    var active = selectedDeviceId === device.id;
    var group = node("div", "device-tab");
    var tab = node("button", "tab" + (active ? " active" : ""));
    tab.type = "button";
    tab.dataset.id = device.id;
    tab.setAttribute("aria-pressed", String(active));
    tab.title = device.id === "all" ? device.name : device.name + (device.online ? " · 在线" : " · 离线");
    tab.setAttribute("aria-label", tab.title);
    tab.append(iconNode(device.icon), node("span", "tab-name", device.name));
    group.appendChild(tab);
    if (device.id !== "all") {
      tab.appendChild(node("span", "tab-dot " + (device.online ? "online" : "offline")));
      if (isHost && !device.online && device.id !== QQ_INBOX) {
        var remove = iconButton("close", "移除 " + device.name, "tab-delete");
        remove.dataset.delid = device.id;
        group.appendChild(remove);
      }
    }
    if (device.id === focusedId) restoreFocus = wasRemoving && remove ? remove : tab;
    parent.appendChild(group);
  }

  var fragment = document.createDocumentFragment();
  appendTab(fragment, { id: "all", icon: "devices", name: "全部设备" });
  if (devices[QQ_INBOX]) appendTab(fragment, devices[QQ_INBOX]);
  Object.values(devices)
    .filter(function(device) { return device.id !== myDeviceId && device.id !== QQ_INBOX; })
    .sort(function(a, b) { return Number(b.online) - Number(a.online); })
    .forEach(function(device) { appendTab(fragment, device); });
  deviceTabsEl.replaceChildren(fragment);
  if (focusedId) (restoreFocus || deviceTabsEl.querySelector(".tab.active")).focus();

  var selected = devices[selectedDeviceId];
  $("#chatTitle").textContent = selected ? selected.name : "全部设备";
  var destination = $("#chatDestination");
  if (selectedDeviceId === QQ_INBOX && selected) {
    destination.textContent = selected.error || (!selected.enabled ? "QQ 收发已关闭" :
      !selected.online ? "正在连接 QQ" : selected.pair_code ?
      "给 QQ 机器人发送「绑定 " + selected.pair_code + "」" : "已连接 · 与 QQ 机器人私聊");
  } else {
    destination.textContent = selected
      ? (selected.online ? "设备在线" : "设备离线") + " · 仅此设备可接收"
      : "消息与文件将发送给所有已配对设备";
  }
}

function getFilteredMessages() {
  var msgs;
  if (selectedDeviceId === "all") {
    msgs = allHistory.filter(function(m) { return m.to_id !== QQ_INBOX; });
  } else if (selectedDeviceId === QQ_INBOX) {
    msgs = allHistory.filter(function(m) { return m.to_id === QQ_INBOX; });
  } else {
    msgs = allHistory.filter(function(m) {
      return (m.from_id === selectedDeviceId && m.to_id === myDeviceId) ||
        (m.from_id === myDeviceId && m.to_id === selectedDeviceId);
    });
  }
  if (searchQuery) {
    var q = searchQuery.toLowerCase();
    msgs = msgs.filter(function(m) {
      return (m.content || "").toLowerCase().indexOf(q) >= 0 || (m.filename || "").toLowerCase().indexOf(q) >= 0;
    });
  }
  if (selectedDate) {
    msgs = msgs.filter(function(m) { return sameDay(new Date(m.timestamp), selectedDate); });
  }
  return msgs;
}

function renderChat() {
  var msgs = getFilteredMessages();
  var fragment = document.createDocumentFragment();

  function addBanner(text, buttonText, onClick) {
    var banner = node("div", "search-banner", text + " ");
    var button = node("button", "", buttonText);
    button.type = "button";
    button.addEventListener("click", onClick);
    banner.appendChild(button);
    fragment.appendChild(banner);
  }

  if (searchQuery) addBanner("“" + searchQuery + "” · " + msgs.length + " 条结果", "清除搜索", window.clearSearch);
  if (selectedDate) addBanner("日期 · " + dateKey(selectedDate), "查看全部", window.clearDateFilter);

  var lastDate = "";
  msgs.forEach(function(message) {
    var date = new Date(message.timestamp).toLocaleDateString("zh-CN");
    if (date !== lastDate) {
      fragment.appendChild(node("div", "date-sep", date));
      lastDate = date;
    }

    var self = message.to_id === QQ_INBOX ? message.from_id !== QQ_INBOX : message.from_id === myDeviceId;
    var device = devices[message.from_id];
    var name = self ? "我" : (device ? device.name : message.from_name || "设备");
    var row = node("div", "msg-row " + (self ? "self" : "other"));
    row.dataset.msgId = message.id;
    if (selectMode) {
      var checkbox = node("input", "msg-check-input");
      checkbox.type = "checkbox";
      checkbox.dataset.id = message.id;
      checkbox.setAttribute("aria-label", "选择 " + name + " 的消息 · " + formatTime(message.timestamp));
      checkbox.checked = selectedMessages.has(message.id);
      var checkboxWrap = node("div", "msg-checkbox");
      checkboxWrap.appendChild(checkbox);
      row.appendChild(checkboxWrap);
    }
    var avatar = node("div", "msg-avatar-sm");
    avatar.appendChild(iconNode(self ? "person" : (device ? device.icon : "devices")));
    row.appendChild(avatar);

    var body = node("div");
    if (message.type !== "file") {
      var bubble = node("div", "msg-bubble");
      bubble.textContent = message.content;
      body.appendChild(bubble);
    } else if (message.preview) {
      var bubble = node(selectMode ? "div" : "button", "image-bubble");
      if (!selectMode) {
        bubble.type = "button";
        bubble.setAttribute("aria-label", "预览 " + message.filename);
        bubble.addEventListener("click", function() { openLightbox(image.src, message.filename); });
      }
      var image = node("img");
      image.src = fileUrl(message, true);
      image.alt = message.filename;
      image.loading = "lazy";
      bubble.appendChild(image);
      body.appendChild(bubble);
    } else {
      var category = getFileType(message.filename);
      var card = downloadLink(message, "file-card");
      var meta = node("div", "file-meta");
      var description = message.folder_name ? "文件夹 · ZIP · " : "";
      meta.append(node("div", "file-name", message.folder_name || message.filename),
        node("div", "file-size", description + (formatSize(message.size) || "0 B")));
      card.append(iconNode(message.folder_name ? "folder_zip" : FILE_CAT_ICONS[category], "file-icon"),
        meta, iconNode("download", "file-download"));
      if (selectMode) {
        card.removeAttribute("href");
        card.removeAttribute("title");
      }
      body.appendChild(card);
    }
    body.appendChild(node("div", "msg-time", name + " · " + formatTime(message.timestamp)));
    row.appendChild(body);
    fragment.appendChild(row);
  });

  if (!msgs.length) {
    var empty = node("div", "empty-state");
    var emblem = node("span", "empty-emblem");
    emblem.appendChild(iconNode(searchQuery || selectedDate ? "search" : "sync_alt"));
    empty.append(emblem, node("h3", "", searchQuery || selectedDate ? "没有匹配的记录" : "暂无传输记录"));
    if (!searchQuery && !selectedDate) {
      empty.appendChild(node("p", "", "输入消息，或添加要发送的文件。"));
    }
    fragment.appendChild(empty);
  }

  chatMessages.replaceChildren(fragment);
  if (selectMode) {
    chatMessages.classList.add("select-mode");
  } else {
    chatMessages.classList.remove("select-mode");
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }
  renderSelectBar();
}

// 鈹€鈹€鈹€ Calendar 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
function getMessageDates() {
  var set = {};
  allHistory.forEach(function(m) { set[dateKey(new Date(m.timestamp))] = true; });
  return set;
}

function renderCalendar() {
  var active = document.activeElement;
  var focusKey = calendarEl.contains(active) ? active.dataset.calendarFocus : null;
  var year = calendarDate.getFullYear();
  var month = calendarDate.getMonth();
  var today = new Date();
  var start = year - 5;
  var header = node("div", "cal-header");
  var period = calendarView === "day" ? "月" : calendarView === "month" ? "年" : "十二年";
  var prev = iconButton("chevron_left", "上一" + period, "cal-nav-btn");
  var next = iconButton("chevron_right", "下一" + period, "cal-nav-btn");
  prev.dataset.calendarFocus = "prev";
  next.dataset.calendarFocus = "next";

  function move(direction) {
    calendarDate = calendarView === "day"
      ? new Date(year, month + direction, 1)
      : new Date(year + direction * (calendarView === "year" ? 12 : 1), month, 1);
    renderCalendar();
  }

  prev.addEventListener("click", function() { move(-1); });
  next.addEventListener("click", function() { move(1); });
  var title = calendarView === "year"
    ? node("span", "cal-title-label", start + "–" + (start + 11) + " 年")
    : node("button", "cal-title", calendarView === "day" ? year + " 年 " + (month + 1) + " 月" : year + " 年");
  if (calendarView !== "year") {
    title.type = "button";
    title.dataset.calendarFocus = "period";
    title.setAttribute("aria-label", title.textContent + (calendarView === "day" ? "，选择月份" : "，选择年份"));
    title.addEventListener("click", function() {
      calendarView = calendarView === "day" ? "month" : "year";
      renderCalendar();
    });
  }
  header.append(prev, title, next);
  var view = node("div", calendarView === "day" ? "cal-days" : "cal-grid");
  var columns = null;

  if (calendarView === "day") {
    columns = node("div", "cal-weekdays");
    ["日", "一", "二", "三", "四", "五", "六"].forEach(function(day) {
      columns.appendChild(node("span", "", day));
    });
    var msgDates = getMessageDates();
    var first = new Date(year, month, 1).getDay();
    var last = new Date(year, month + 1, 0).getDate();
    for (var i = 0; i < first; i++) view.appendChild(node("span"));
    for (var day = 1; day <= last; day++) {
      const date = new Date(year, month, day);
      const key = dateKey(date);
      const selected = selectedDate && sameDay(date, selectedDate);
      const current = sameDay(date, today);
      const button = node("button", "cal-day" + (current ? " today" : "") + (selected ? " selected" : ""), day);
      button.type = "button";
      button.dataset.calendarFocus = key;
      button.setAttribute("aria-label", year + " 年 " + (month + 1) + " 月 " + day + " 日" + (msgDates[key] ? "，有传输记录" : ""));
      button.setAttribute("aria-pressed", String(Boolean(selected)));
      if (current) button.setAttribute("aria-current", "date");
      if (msgDates[key]) button.appendChild(node("span", "dot"));
      button.addEventListener("click", function() {
        selectedDate = date;
        renderChat();
        if (compactLayout.matches) setSidebarOpen(false, true);
        renderCalendar();
      });
      view.appendChild(button);
    }
  } else {
    var choosingMonth = calendarView === "month";
    for (let index = 0; index < 12; index++) {
      const current = choosingMonth ? year === today.getFullYear() && index === today.getMonth() : start + index === today.getFullYear();
      const button = node("button", "cal-grid-item" + (current ? " current" : ""), (choosingMonth ? index + 1 + " 月" : start + index + " 年"));
      button.type = "button";
      button.dataset.calendarFocus = (choosingMonth ? "month-" : "year-") + index;
      button.addEventListener("click", function() {
        calendarDate = choosingMonth ? new Date(year, index, 1) : new Date(start + index, month, 1);
        calendarView = choosingMonth ? "day" : "month";
        renderCalendar();
      });
      view.appendChild(button);
    }
  }

  calendarEl.replaceChildren(header);
  if (columns) calendarEl.appendChild(columns);
  calendarEl.appendChild(view);
  if (focusKey) {
    var focusTarget = calendarEl.querySelector('[data-calendar-focus="' + focusKey + '"]');
    (focusTarget || view.querySelector(".current, .today") || view.querySelector("button")).focus();
  }
}

window.clearSearch = function() {
  searchQuery = "";
  searchInput.value = "";
  renderChat();
  (sidebarEl.classList.contains("collapsed") ? chatMessages : searchInput).focus();
};
window.clearDateFilter = function() {
  selectedDate = null;
  renderCalendar();
  renderChat();
  chatMessages.focus();
};

// --- File Organizer ---
function renderFileOrganizer() {
  var files = allHistory.filter(function(m) { return m.type === "file"; });

  // Count per category
  var counts = { all: files.length };
  FILE_CAT_ORDER.forEach(function(c) { if (c !== "all") counts[c] = 0; });
  files.forEach(function(m) { var c = getFileType(m.filename); counts[c] = (counts[c] || 0) + 1; });

  // Filter
  if (fileFilter !== "all") {
    files = files.filter(function(m) { return getFileType(m.filename) === fileFilter; });
  }

  // Sort
  files.sort(function(a, b) {
    var va, vb;
    if (fileSortBy === "name") {
      va = (a.filename || "").toLowerCase();
      vb = (b.filename || "").toLowerCase();
      return fileSortDir === "asc" ? va.localeCompare(vb) : vb.localeCompare(va);
    } else if (fileSortBy === "size") {
      va = a.size || 0; vb = b.size || 0;
    } else {
      va = new Date(a.timestamp).getTime(); vb = new Date(b.timestamp).getTime();
    }
    return fileSortDir === "asc" ? va - vb : vb - va;
  });

  var activeControl = fileOrgEl.contains(document.activeElement) ? document.activeElement : null;
  var nextFocus;

  var header = node("div", "fo-header");
  header.append(iconNode("folder_open"), node("h3", "fo-title", "传输文件"));

  var filters = node("div", "fo-filters");
  FILE_CAT_ORDER.forEach(function(cat) {
    var active = fileFilter === cat;
    var chip = node("button", "fo-chip" + (active ? " active" : ""), FILE_CAT_LABELS[cat]);
    chip.type = "button";
    chip.dataset.cat = cat;
    chip.setAttribute("aria-pressed", String(active));
    if (counts[cat]) chip.appendChild(node("span", "fo-badge", counts[cat]));
    if (activeControl && activeControl.dataset.cat === cat) nextFocus = chip;
    filters.appendChild(chip);
  });

  var sort = node("div", "fo-sort");
  sort.setAttribute("role", "group");
  sort.setAttribute("aria-label", "文件排序");
  ["time", "name", "size"].forEach(function(by) {
    var active = fileSortBy === by;
    var button = node("button", "fo-sort-btn" + (active ? " active" : ""), FILE_SORT_LABELS[by]);
    button.type = "button";
    button.dataset.sort = by;
    button.setAttribute("aria-pressed", String(active));
    if (activeControl && activeControl.dataset.sort === by) nextFocus = button;
    sort.appendChild(button);
  });
  var ascending = fileSortDir === "asc";
  var direction = iconButton(ascending ? "arrow_upward" : "arrow_downward",
    ascending ? "当前升序，切换为降序" : "当前降序，切换为升序", "fo-dir-btn");
  direction.dataset.dirToggle = "";
  if (activeControl && "dirToggle" in activeControl.dataset) nextFocus = direction;
  sort.appendChild(direction);

  fileOrgEl.replaceChildren(header, filters, sort);
  if (nextFocus) nextFocus.focus({ preventScroll: true });
  var list = node("div", "fo-list");
  if (!files.length) list.appendChild(node("div", "fo-empty", "暂无文件"));
  files.forEach(function(message) {
    var category = getFileType(message.filename);
    var item = downloadLink(message, "fo-item");
    var meta = node("div", "fo-item-meta");
    var description = [message.folder_name ? "文件夹 · ZIP" : "", formatSize(message.size), message.from_name, formatTimeShort(message.timestamp)]
      .filter(Boolean).join(" · ");
    meta.append(node("div", "fo-item-name", message.folder_name || message.filename), node("div", "fo-item-info", description));
    item.append(iconNode(message.folder_name ? "folder_zip" : FILE_CAT_ICONS[category], "fo-item-icon " + category),
      meta, iconNode("download", "fo-item-dl"));
    list.appendChild(item);
  });
  fileOrgEl.appendChild(list);
}

// 鈹€鈹€鈹€ Send message 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€

// --- Select mode functions ---
function renderSelectBar() {
  deleteSelectedBtn.disabled = pendingDelete;
  if (!selectMode) {
    selectActionBar.classList.add("hidden");
    chatComposer.classList.remove("hidden");
    return;
  }
  selectActionBar.classList.remove("hidden");
  chatComposer.classList.add("hidden");
  selectCountEl.textContent = "\u5df2\u9009 " + selectedMessages.size + " \u9879";
}

function toggleSelectMode() {
  selectMode = !selectMode;
  selectBtn.setAttribute("aria-pressed", String(selectMode));
  if (!selectMode) {
    selectedMessages.clear();
    selectBtn.classList.remove("active");
  } else {
    selectBtn.classList.add("active");
  }
  renderChat();
}

function selectAllVisible() {
  var msgs = getFilteredMessages();
  var allSelected = msgs.every(function(m) { return selectedMessages.has(m.id); });
  if (allSelected) {
    msgs.forEach(function(m) { selectedMessages.delete(m.id); });
  } else {
    msgs.forEach(function(m) { selectedMessages.add(m.id); });
  }
  renderChat();
}

function copySelected() {
  var texts = [];
  allHistory.forEach(function(m) {
    if (!selectedMessages.has(m.id)) return;
    if (m.type === "file") {
      texts.push(m.filename || "");
    } else {
      texts.push(m.content || "");
    }
  });
  if (!texts.length) { showToast("\u672a\u9009\u4e2b\u4efb\u4f55\u5185\u5bb9"); return; }
  var joined = texts.join("\n");
  if (navigator.clipboard) {
    navigator.clipboard.writeText(joined).then(function() {
      showToast("\u5df2\u590d\u5236 " + texts.length + " \u9879\u5185\u5bb9");
    }).catch(function() {
      showToast("\u590d\u5236\u5931\u8d25");
    });
  } else {
    showToast("\u6d4f\u89c8\u5668\u4e0d\u652f\u6301\u590d\u5236");
  }
}

function downloadSelected() {
  var count = 0;
  allHistory.forEach(function(m) {
    if (!selectedMessages.has(m.id)) return;
    if (m.type === "file") {
      var link = downloadLink(m);
      document.body.appendChild(link);
      link.click();
      link.remove();
      count++;
    }
  });
  if (count) {
    showToast("\u6b63\u5728\u4e0b\u8f7d " + count + " \u4e2a\u6587\u4ef6");
  } else {
    showToast("\u672a\u9009\u4e2b\u4efb\u4f55\u6587\u4ef6");
  }
}

function deleteSelected() {
  var ids = Array.from(selectedMessages);
  if (!ids.length) { showToast("\u672a\u9009\u4e2b\u4efb\u4f55\u5185\u5bb9"); return; }
  if (!confirm("\u786e\u5b9a\u5220\u9664\u5df2\u9009\u7684 " + ids.length + " \u9879\u5185\u5bb9\uff1f")) return;
  if (pendingDelete) return;
  if (!readyToSend()) { showToast("尚未连接，请稍后重试"); return; }
  pendingDelete = true;
  renderSelectBar();
  ws.send(JSON.stringify({ action: "delete_messages", ids: ids }));
}

function sendMessage() {
  const target = selectedDeviceId;
  const text = msgInput.value.trim();
  const attachments = (attachmentDrafts.get(target) || []).filter(function(item) {
    return item.status === "ready" || item.status === "error";
  });
  if (attachmentReads.has(target) || (!text && !attachments.length)) return;
  if (target === QQ_INBOX) {
    if (pendingQQText || !canSendQQ()) return;
    if (text) {
      ws.send(JSON.stringify({ action: "send_qq_text", content: text }));
      pendingQQText = text;
    }
    if (attachments.length) queueAttachments(target, attachments);
    renderAttachments();
    return;
  }
  if (!readyToSend()) { showToast("尚未连接，请稍后重试"); return; }
  if (text) {
    ws.send(JSON.stringify({ action: "send_message", to: target, content: text }));
    msgInput.value = "";
  }
  if (attachments.length) queueAttachments(target, attachments);
}

function addAttachments(target, items) {
  if (target === QQ_INBOX) {
    const folders = items.filter(function(item) { return item.folder; });
    folders.forEach(discardNativeSelection);
    if (folders.length) showToast("请先把文件夹压缩成 ZIP，再发到 QQ");
    items = items.filter(function(item) { return !item.folder; });
  }
  if (target !== "all" && !devices[target]) {
    items.forEach(discardNativeSelection);
    return;
  }
  if (!items.length) return;
  for (const item of items) {
    item.uploadId = Array.from(crypto.getRandomValues(new Uint8Array(16)), function(byte) {
      return byte.toString(16).padStart(2, "0");
    }).join("");
    item.status = "ready";
  }
  attachmentDrafts.set(target, (attachmentDrafts.get(target) || []).concat(items));
  if (target === selectedDeviceId) renderAttachments();
}

function discardNativeSelection(item) {
  if (item.selection) {
    window.pywebview.api.discard_folder(item.selection).catch(function(error) { console.error(error); });
  }
}

function discardAttachmentDraft(target) {
  (attachmentDrafts.get(target) || []).forEach(discardNativeSelection);
  attachmentDrafts.delete(target);
}

function removeAttachment(target, item) {
  const items = (attachmentDrafts.get(target) || []).filter(function(other) { return other !== item; });
  if (items.length) attachmentDrafts.set(target, items);
  else attachmentDrafts.delete(target);
  if (target === selectedDeviceId) renderAttachments();
}

function renderAttachments() {
  const target = selectedDeviceId;
  const qq = target === QQ_INBOX;
  folderBtn.hidden = qq;
  msgInput.placeholder = qq ? "发送到QQ" : "输入消息";
  const items = attachmentDrafts.get(target) || [];
  const reading = attachmentReads.has(target);
  const fragment = document.createDocumentFragment();
  for (const item of items) {
    const busy = item.status === "queued" || item.status === "uploading";
    const row = node("li", "attachment-item");
    const name = node("span", "attachment-name", item.name);
    name.title = item.name;
    let detail = item.folder ? "文件夹" : formatSize(item.selection ? item.size : item.file.size) || "0 B";
    if (item.status === "queued") detail = "等待上传";
    if (item.status === "uploading") detail = "正在上传…";
    if (item.status === "error") detail = item.error;
    const status = node("span", "attachment-detail" + (item.status === "error" ? " attachment-error" : ""), detail);
    status.title = detail;
    row.append(iconNode(item.folder ? "folder" : "attach_file"), name, status);

    if (item.status === "error") {
      const retry = node("button", "icon-btn attachment-retry", "重试");
      retry.type = "button";
      retry.setAttribute("aria-label", "重试 " + item.name);
      retry.addEventListener("click", function() {
        if (qq ? !canSendQQ() : !readyToSend()) { showToast("尚未连接，请稍后重试"); return; }
        queueAttachments(target, [item]);
      });
      row.appendChild(retry);
    }
    if (!busy) {
      const remove = iconButton("close", "移除 " + item.name, "attachment-remove");
      remove.addEventListener("click", function() {
        discardNativeSelection(item);
        removeAttachment(target, item);
      });
      row.appendChild(remove);
    }
    fragment.appendChild(row);
  }
  attachmentList.replaceChildren(fragment);
  attachmentStatus.textContent = reading ? "正在读取附件…" : "";
  attachmentStatus.classList.toggle("hidden", !reading);
  attachmentDraft.classList.toggle("hidden", !items.length && !reading);
  sendBtn.disabled = reading || (qq && (Boolean(pendingQQText) || !canSendQQ()));
}

async function uploadAttachment(target, item) {
  const query = new URLSearchParams({ to: target, upload_id: item.uploadId });
  const url = item.folder ? "/api/upload-folder" : "/api/upload";
  let body;
  if (item.selection) {
    query.set("selection", item.selection);
  } else {
    body = new FormData();
    if (item.folder) {
      query.set("name", item.name);
      for (const entry of item.entries) {
        // A multipart filename can drop directory components in transit.
        const path = encodeURIComponent(entry.path);
        if (entry.file) body.append("file:" + path, entry.file);
        else body.append("directory:" + path, "");
      }
    } else {
      body.append("file", item.file);
    }
  }
  let response;
  try {
    response = await fetch(url + "?" + query, { method: "POST", body: body });
  } catch (error) {
    throw new Error("连接中断，请重试", { cause: error });
  }
  if (!response.ok) throw new Error((await response.text()) || "上传失败");
  return (await response.json()).message;
}

function queueAttachments(target, items) {
  items.forEach(function(item) { item.status = "queued"; });
  if (target === selectedDeviceId) renderAttachments();
  uploadQueue = uploadQueue.then(async function() {
    for (const item of items) {
      if (!(attachmentDrafts.get(target) || []).includes(item)) continue;
      item.status = "uploading";
      if (target === selectedDeviceId) renderAttachments();
      try {
        const message = await uploadAttachment(target, item);
        handleServerMessage({ action: "new_message", message: message });
        removeAttachment(target, item);
      } catch (error) {
        item.status = "error";
        item.error = error.message || "上传失败，请重试";
        if (target === selectedDeviceId) renderAttachments();
      }
    }
  });
}

async function readAttachments(target, read) {
  attachmentReads.set(target, (attachmentReads.get(target) || 0) + 1);
  if (target === selectedDeviceId) renderAttachments();
  try {
    await read();
  } catch (error) {
    console.error(error);
    showToast("无法读取所选附件，请重新选择");
  } finally {
    const remaining = attachmentReads.get(target) - 1;
    if (remaining) attachmentReads.set(target, remaining);
    else attachmentReads.delete(target);
    if (target === selectedDeviceId) renderAttachments();
  }
}

function readEntryFile(entry) {
  return new Promise(function(resolve, reject) { entry.file(resolve, reject); });
}

async function readFolderEntry(folder) {
  const entries = [];
  async function readDirectory(directory, parent) {
    const reader = directory.createReader();
    while (true) {
      const children = await new Promise(function(resolve, reject) { reader.readEntries(resolve, reject); });
      if (!children.length) return;
      for (const child of children) {
        const path = parent ? parent + "/" + child.name : child.name;
        if (child.isDirectory) {
          entries.push({ path: path });
          await readDirectory(child, path);
        } else if (child.isFile) {
          entries.push({ path: path, file: await readEntryFile(child) });
        }
      }
    }
  }
  await readDirectory(folder, "");
  return { name: folder.name, entries: entries, folder: true };
}

function foldersFromFiles(files) {
  const folders = new Map();
  for (const file of files) {
    const path = file.webkitRelativePath;
    const slash = path.indexOf("/");
    if (slash < 1) throw new Error("文件夹相对路径不可用");
    const name = path.slice(0, slash);
    if (!folders.has(name)) folders.set(name, { name: name, entries: [], folder: true });
    folders.get(name).entries.push({ path: path.slice(slash + 1), file: file });
  }
  return Array.from(folders.values());
}

function captureDrop(transfer) {
  const items = Array.from(transfer.items || []).filter(function(item) { return item.kind === "file"; });
  if (!items.length) return Array.from(transfer.files, function(file) { return { file: file }; });
  return items.map(function(item) {
    const getEntry = item.getAsEntry || item.webkitGetAsEntry;
    const entry = getEntry && getEntry.call(item);
    return entry ? { entry: entry } : { file: item.getAsFile() };
  });
}

function isFileDrag(event) {
  return event.dataTransfer && Array.from(event.dataTransfer.types || []).includes("Files");
}

let fileDragDepth = 0;
function clearFileDrop() {
  fileDragDepth = 0;
  fileDropOverlay.classList.add("hidden");
}

document.addEventListener("dragenter", function(event) {
  if (!isFileDrag(event)) return;
  event.preventDefault();
  fileDragDepth++;
  if (pairingScreen.hidden && !selectMode) fileDropOverlay.classList.remove("hidden");
});

document.addEventListener("dragover", function(event) {
  if (!isFileDrag(event)) return;
  event.preventDefault();
  const canDrop = pairingScreen.hidden && !selectMode;
  event.dataTransfer.dropEffect = canDrop ? "copy" : "none";
  fileDropOverlay.classList.toggle("hidden", !canDrop);
});

document.addEventListener("dragleave", function() {
  if (fileDragDepth > 0) fileDragDepth--;
  if (!fileDragDepth) clearFileDrop();
});
window.addEventListener("blur", clearFileDrop);

document.addEventListener("drop", function(event) {
  clearFileDrop();
  if (!isFileDrag(event) && !(event.dataTransfer && event.dataTransfer.files.length)) return;
  event.preventDefault();
  if (!pairingScreen.hidden || selectMode) return;
  const target = selectedDeviceId;
  const items = captureDrop(event.dataTransfer);
  readAttachments(target, async function() {
    const attachments = [];
    for (const item of items) {
      try {
        if (item.entry && item.entry.isDirectory) {
          attachments.push(await readFolderEntry(item.entry));
        } else {
          const file = item.entry ? await readEntryFile(item.entry) : item.file;
          if (file) attachments.push({ name: file.name, file: file });
        }
      } catch (error) {
        console.error(error);
        showToast("无法读取拖入的附件 · " + item.entry.name);
      }
    }
    addAttachments(target, attachments);
  });
});

// 鈹€鈹€鈹€ Emoji picker 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
function initEmojiPicker() {
  var html = "";
  EMOJIS.forEach(function(e) { html += '<button data-e="' + e + '">' + e + '</button>'; });
  emojiPicker.innerHTML = html;
  emojiPicker.addEventListener("click", function(ev) {
    var btn = ev.target.closest("button[data-e]");
    if (!btn) return;
    var pos = msgInput.selectionStart ?? msgInput.value.length;
    msgInput.value = msgInput.value.slice(0, pos) + btn.dataset.e + msgInput.value.slice(pos);
    msgInput.focus();
    msgInput.setSelectionRange(pos + btn.dataset.e.length, pos + btn.dataset.e.length);
  });
}

// 鈹€鈹€鈹€ Sidebar toggle 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
function setSidebarOpen(open, moveFocus) {
  const modal = open && compactLayout.matches;
  sidebarEl.classList.toggle("collapsed", !open);
  sidebarShow.classList.toggle("hidden", open);
  sidebarShow.setAttribute("aria-expanded", String(open));
  sidebarScrim.hidden = !modal;
  $(".top-bar").inert = modal;
  $(".device-nav").inert = modal;
  $(".chat-main").inert = modal;
  if (modal) {
    sidebarEl.setAttribute("role", "dialog");
    sidebarEl.setAttribute("aria-modal", "true");
  } else {
    sidebarEl.removeAttribute("role");
    sidebarEl.removeAttribute("aria-modal");
  }
  if (moveFocus) (open ? sidebarToggle : sidebarShow).focus();
}

sidebarToggle.addEventListener("click", function() { setSidebarOpen(false, true); });
sidebarShow.addEventListener("click", function() { setSidebarOpen(true, true); });
sidebarScrim.addEventListener("click", function() { setSidebarOpen(false, true); });
sidebarEl.addEventListener("keydown", function(event) {
  if (!compactLayout.matches) return;
  if (event.key === "Escape") {
    event.preventDefault();
    setSidebarOpen(false, true);
  }
  if (event.key === "Tab") {
    const controls = sidebarEl.querySelectorAll("button, input, a[href]");
    const first = controls[0], last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }
});
compactLayout.addEventListener("change", function() {
  setSidebarOpen(!compactLayout.matches, sidebarEl.contains(document.activeElement) || document.activeElement === sidebarShow);
});

// 鈹€鈹€鈹€ Search 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
var searchTimer = null;
searchInput.addEventListener("input", function() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(function() {
    searchQuery = searchInput.value.trim();
    selectedDate = null;
    renderCalendar();
    renderChat();
  }, 300);
});

// 鈹€鈹€鈹€ Event listeners 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
sendBtn.addEventListener("click", sendMessage);
msgInput.addEventListener("keydown", function(event) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    sendMessage();
  }
});
fileBtn.addEventListener("click", function() {
  filePickerTarget = selectedDeviceId;
  fileInput.click();
});
fileInput.addEventListener("change", function() {
  const files = Array.from(fileInput.files, function(file) { return { name: file.name, file: file }; });
  fileInput.value = "";
  addAttachments(filePickerTarget, files);
});
if ("webkitdirectory" in folderInput) folderBtn.classList.remove("hidden");
window.addEventListener("pywebviewready", function() {
  if (window.pywebview.api.choose_folder) folderBtn.classList.remove("hidden");
  receiveMenuDrops();
});
document.addEventListener("lan-transfer-menu-drop", receiveMenuDrops);

async function receiveMenuDrops() {
  const api = window.pywebview && window.pywebview.api;
  if (!api || !api.take_menu_drops) return;
  const target = selectedDeviceId;
  await readAttachments(target, async function() {
    const drop = await api.take_menu_drops();
    if (!drop) return;
    addAttachments(target, drop.items);
    if (drop.failed) showToast("有 " + drop.failed + " 项无法读取，请拖入普通文件");
  });
}
folderBtn.addEventListener("click", function() {
  const target = selectedDeviceId;
  const nativeApi = window.pywebview && window.pywebview.api;
  if (!nativeApi || !nativeApi.choose_folder) {
    folderPickerTarget = target;
    folderInput.click();
    return;
  }
  readAttachments(target, async function() {
    const chosen = await nativeApi.choose_folder();
    if (chosen) addAttachments(target, [{ selection: chosen.selection, name: chosen.name, folder: true }]);
  });
});
folderInput.addEventListener("change", function() {
  const target = folderPickerTarget;
  const directories = Array.from(folderInput.webkitEntries || []).filter(function(entry) { return entry.isDirectory; });
  const files = Array.from(folderInput.files);
  folderInput.value = "";
  readAttachments(target, async function() {
    if (directories.length) {
      for (const directory of directories) addAttachments(target, [await readFolderEntry(directory)]);
    } else if (files.length) {
      addAttachments(target, foldersFromFiles(files));
    } else {
      showToast("请将空文件夹拖入窗口");
    }
  });
});
function setEmojiPicker(open) {
  emojiPicker.classList.toggle("hidden", !open);
  emojiBtn.setAttribute("aria-expanded", String(open));
}
emojiBtn.addEventListener("click", function() { setEmojiPicker(emojiPicker.classList.contains("hidden")); });
document.addEventListener("click", function(event) {
  if (!emojiPicker.contains(event.target) && !emojiBtn.contains(event.target)) setEmojiPicker(false);
});
$(".emoji-wrapper").addEventListener("keydown", function(event) {
  if (event.key === "Escape" && !emojiPicker.classList.contains("hidden")) {
    event.stopPropagation();
    setEmojiPicker(false);
    emojiBtn.focus();
  }
});

// 鈹€鈹€鈹€ Init 鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€
initEmojiPicker();

// Event delegation for device tabs (bound once, survives DOM rebuilds)
deviceTabsEl.addEventListener("click", function(e) {
  // Check if delete button (or its child) was clicked
  var delEl = e.target.closest(".tab-delete");
  if (delEl) {
    e.stopPropagation();
    var did = delEl.dataset.delid;
    if (did && readyToSend()) {
      ws.send(JSON.stringify({ action: "delete_device", device_id: did }));
    }
    return;
  }
  // Otherwise treat as tab selection
  var tabEl = e.target.closest(".tab");
  if (tabEl) openConversation(tabEl.dataset.id);
});

function openConversation(deviceId) {
  selectConversation(deviceId);
  selectedDate = null;
  searchQuery = "";
  searchInput.value = "";
  renderDeviceTabs();
  renderCalendar();
  renderChat();
  renderAttachments();
}

// Event delegation for file organizer
fileOrgEl.addEventListener("click", function(e) {
  var chip = e.target.closest(".fo-chip");
  if (chip) {
    fileFilter = chip.dataset.cat;
    renderFileOrganizer();
    return;
  }
  var sortBtn = e.target.closest(".fo-sort-btn");
  if (sortBtn) {
    fileSortBy = sortBtn.dataset.sort;
    renderFileOrganizer();
    return;
  }
  var dirBtn = e.target.closest("[data-dir-toggle]");
  if (dirBtn) {
    fileSortDir = fileSortDir === "asc" ? "desc" : "asc";
    renderFileOrganizer();
    return;
  }
});

const settingsDialog = $("#settingsDialog");
const quitBehavior = $("#quitBehavior");
let appVersionLoaded = false;

const qqSetupDialog = $("#qqSetupDialog");
const qqSetupForm = $("#qqSetupForm");
const qqSetupSubmit = $("#qqSetupSubmit");
const qqSetupFeedback = $("#qqSetupFeedback");
let editingQQSetup = false;

function renderQQSetup() {
  if (!qqSetupDialog.open) return;
  const inbox = devices[QQ_INBOX];
  const showProgress = Boolean(inbox && inbox.enabled && !editingQQSetup);
  qqSetupForm.hidden = showProgress;
  $("#qqSetupProgress").hidden = !showProgress;
  if (!showProgress) return;
  const pairing = inbox.online && Boolean(inbox.pair_code);
  const connected = inbox.online && !inbox.pair_code;
  $("#qqSetupStep").textContent = connected ? "已连接QQ" : pairing ? "绑定你的 QQ 账号" : "正在连接 QQ 机器人";
  $("#qqSetupStatus").textContent = connected ? "可以在 QQ 私聊和电脑之间收发。" : pairing ?
    "在 QQ 打开刚创建的机器人私聊，把这条命令原样发送。绑定完成后，这里会自动更新。" :
    inbox.error || "连接成功后，这里会显示绑定命令。";
  $("#qqSetupPairing").hidden = !pairing;
  $("#qqSetupCommand").textContent = pairing ? "绑定 " + inbox.pair_code : "";
  $("#qqOpenInbox").hidden = !connected;
}

$("#qqSetupBtn").addEventListener("click", function() {
  editingQQSetup = false;
  qqSetupFeedback.textContent = "";
  qqSetupDialog.showModal();
  renderQQSetup();
  if (!$("#qqSetupProgress").hidden) $("#qqSetupStep").focus();
});

qqSetupDialog.addEventListener("close", function() {
  qqSetupForm.reset();
  qqSetupFeedback.textContent = "";
});

$("#qqPlatformLink").addEventListener("click", function(event) {
  const api = window.pywebview && window.pywebview.api;
  if (api && api.open_about_link) {
    event.preventDefault();
    api.open_about_link("qq_platform").catch(function() { qqSetupFeedback.textContent = "无法打开 QQ 开放平台。"; });
  }
});

$("#qqEditSetup").addEventListener("click", function() {
  editingQQSetup = true;
  qqSetupFeedback.textContent = "";
  renderQQSetup();
  $("#qqAppId").focus();
});

qqSetupForm.addEventListener("submit", async function(event) {
  event.preventDefault();
  if (qqSetupSubmit.disabled) return;
  qqSetupSubmit.disabled = true;
  qqSetupFeedback.textContent = "正在验证 QQ 凭证…";
  try {
    const response = await fetch("/api/qq/setup", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_id: $("#qqAppId").value, app_secret: $("#qqAppSecret").value }),
    });
    if (!response.ok) {
      qqSetupFeedback.textContent = (await response.text()) || "无法连接 QQ，请稍后重试。";
      return;
    }
    const setup = await response.json();
    qqSetupForm.reset();
    qqSetupFeedback.textContent = "";
    editingQQSetup = false;
    if (!devices[QQ_INBOX] || !devices[QQ_INBOX].enabled) {
      devices[QQ_INBOX] = setup.inbox;
      renderDeviceTabs();
    }
    renderQQSetup();
    if (qqSetupDialog.open) $("#qqSetupStep").focus();
  } catch (error) {
    qqSetupFeedback.textContent = "无法连接 QQ，请稍后重试。";
  } finally {
    qqSetupSubmit.disabled = false;
  }
});

$("#qqCopyCommand").addEventListener("click", async function() {
  const command = $("#qqSetupCommand");
  try {
    await navigator.clipboard.writeText(command.textContent);
    qqSetupFeedback.textContent = "已复制。请在 QQ 机器人私聊中粘贴并发送。";
  } catch (error) {
    qqSetupFeedback.textContent = "请手动复制上方的绑定命令。";
  }
});

$("#qqOpenInbox").addEventListener("click", function() {
  qqSetupDialog.close();
  openConversation(QQ_INBOX);
  msgInput.focus();
});

$("#settingsBtn").addEventListener("click", async function() {
  settingsDialog.showModal();
  if (!appVersionLoaded) {
    try {
      const response = await fetch("/api/app-info");
      if (response.ok) {
        const info = await response.json();
        $("#appVersion").textContent = info.version || "";
        appVersionLoaded = true;
      }
    } catch (error) {
      console.error(error);
    }
  }
  const api = window.pywebview && window.pywebview.api;
  if (!api || !api.get_quit_behavior) return;
  $("#quitSettings").classList.remove("hidden");
  const errorMessage = $("#quitBehaviorError");
  quitBehavior.disabled = true;
  errorMessage.textContent = "";
  try {
    quitBehavior.value = await api.get_quit_behavior();
  } catch (error) {
    errorMessage.textContent = "无法读取退出设置";
    return;
  }
  quitBehavior.disabled = false;
});

quitBehavior.addEventListener("change", async function() {
  quitBehavior.disabled = true;
  const errorMessage = $("#quitBehaviorError");
  errorMessage.textContent = "";
  try {
    await window.pywebview.api.set_quit_behavior(quitBehavior.value);
  } catch (error) {
    errorMessage.textContent = "无法保存退出设置";
    try {
      quitBehavior.value = await window.pywebview.api.get_quit_behavior();
    } catch (readError) {
      console.error(readError);
    }
  } finally {
    quitBehavior.disabled = false;
  }
});

settingsDialog.addEventListener("click", function(event) {
  const link = event.target.closest("[data-about-link]");
  const api = window.pywebview && window.pywebview.api;
  if (link && api && api.open_about_link) {
    event.preventDefault();
    api.open_about_link(link.dataset.aboutLink).catch(function() { showToast("无法打开链接"); });
  }
});

$("#qrBtn").addEventListener("click", async function() {
  var existing = document.querySelector(".qr-overlay");
  if (existing) { existing.close(); return; }
  var dialog = node("dialog", "qr-dialog qr-overlay");
  var content = node("div");
  var close = iconButton("close", "关闭配对窗口", "qr-close");
  close.addEventListener("click", function() { dialog.close(); });
  var title = node("h2", "", "连接其他设备");
  title.id = "qrTitle";
  dialog.setAttribute("aria-labelledby", title.id);
  content.setAttribute("role", "status");
  dialog.append(close, iconNode("qr_code"), title, content);
  dialog.addEventListener("close", function() { dialog.remove(); });
  document.body.appendChild(dialog);
  dialog.showModal();
  content.textContent = "正在获取连接信息…";
  try {
    var response = await fetch("/api/lan-info");
    if (!response.ok) throw new Error("Connection information unavailable");
    var info = await response.json();
    content.replaceChildren();
    if (info.code) {
      var image = node("img");
      image.src = "data:image/png;base64," + info.qr;
      image.alt = "扫码配对";
      var manual = node("section", "qr-manual");
      manual.append(
        node("h3", "", "手动连接"),
        node("p", "", "在另一台设备的浏览器打开这个地址，再在网页的「配对码」输入框里输入下方数字。"),
        node("code", "qr-address", info.url),
        node("code", "pairing-number", info.code),
        node("p", "", "配对码 5 分钟内有效，仅供一台新设备使用。")
      );
      content.append(node("p", "", "用另一台设备扫码，浏览器会自动配对。"), image, manual);
    } else {
      content.append(node("code", "qr-address", info.url),
        node("p", "", "请在运行 LAN Transfer 的主机上打开配对二维码。"));
    }
  } catch (error) {
    content.textContent = "获取连接信息失败，请稍后重试。";
  }
});

// --- Select mode event handlers ---
selectBtn.addEventListener("click", toggleSelectMode);
selectAllBtn.addEventListener("click", selectAllVisible);
copySelectedBtn.addEventListener("click", copySelected);
downloadSelectedBtn.addEventListener("click", downloadSelected);
deleteSelectedBtn.addEventListener("click", deleteSelected);

// Event delegation for message checkboxes
chatMessages.addEventListener("click", function(e) {
  if (!selectMode) return;
  var checkInput = e.target.closest(".msg-check-input");
  if (checkInput) {
    var msgId = checkInput.dataset.id;
    if (checkInput.checked) {
      selectedMessages.add(msgId);
    } else {
      selectedMessages.delete(msgId);
    }
    renderSelectBar();
    return;
  }
  // Click on row (not on checkbox itself) toggles selection
  var msgRow = e.target.closest(".msg-row[data-msg-id]");
  if (msgRow) {
    var id = msgRow.dataset.msgId;
    if (selectedMessages.has(id)) {
      selectedMessages.delete(id);
    } else {
      selectedMessages.add(id);
    }
    var cb = msgRow.querySelector(".msg-check-input");
    if (cb) cb.checked = selectedMessages.has(id);
    if (selectedMessages.has(id)) {
      msgRow.classList.add("row-selected");
    } else {
      msgRow.classList.remove("row-selected");
    }
    renderSelectBar();
  }
});

setSidebarOpen(!compactLayout.matches, false);
renderDeviceTabs();
renderCalendar();
renderFileOrganizer();
renderChat();
connect(initialPairCode);
