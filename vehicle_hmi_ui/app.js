(() => {
  "use strict";

  let bridge = null;
  let waveformFrame = null;
  let flashTimer = null;
  let detailTimer = null;
  let volumeDrawerTimer = null;
  let chatTypewriterTimer = null;
  let windowAnimationToken = 0;
  let windowCommandLockEnd = 0;
  let windowCommandLockTimer = null;
  const WINDOW_COMMAND_LOCK_MS = 10000;
  const vehicleCommandButtonSelector = [
    ".all-window-actions button",
    ".window-row:not(.disabled):not([data-window=\"sunroof\"]) button",
    "#headlights button",
    "#rear-lights button",
    "#brake-light-button",
    "#mic",
  ].join(",");
  const vehicleState = {
    volume: 68,
    connected: false,
    listening: false,
    processing: false,
    flashActive: false,
    headlights: "off",
    rearLights: "off",
    signals: "off",
    windows: [false, false, false, false],
    sunroof: false,
    doors: {frontLeft: false, frontRight: false, rearLeft: false, rearRight: false},
    canConnected: false,
    batteryPower: null,
    batteryTemp: null,
    vehicleSpeed: null,
    chatMessages: [],
  };
  const windowStateAssets = {
    // 四個狀態由同一張車身基準圖合成，只替換可升降玻璃區域。
    "00": "assets/light-green-car-side-unified-00.png?v=4",
    "10": "assets/light-green-car-side-unified-10.png?v=4",
    "01": "assets/light-green-car-side-unified-01.png?v=4",
    "11": "assets/light-green-car-side-unified-11.png?v=4",
  };
  const doorStateAssets = {
    "0000": "assets/light-green-car-door-state-0000.png?v=14",
    "0001": "assets/light-green-car-door-state-0001.png?v=14",
    "0010": "assets/light-green-car-door-state-0010.png?v=14",
    "0011": "assets/light-green-car-door-state-0011.png?v=14",
    "0100": "assets/light-green-car-door-state-0100.png?v=14",
    "0101": "assets/light-green-car-door-state-0101.png?v=14",
    "0110": "assets/light-green-car-door-state-0110.png?v=14",
    "0111": "assets/light-green-car-door-state-0111.png?v=14",
    "1000": "assets/light-green-car-door-state-1000.png?v=14",
    "1001": "assets/light-green-car-door-state-1001.png?v=14",
    "1010": "assets/light-green-car-door-state-1010.png?v=14",
    "1011": "assets/light-green-car-door-state-1011.png?v=14",
    "1100": "assets/light-green-car-door-state-1100.png?v=14",
    "1101": "assets/light-green-car-door-state-1101.png?v=14",
    "1110": "assets/light-green-car-door-state-1110.png?v=14",
    "1111": "assets/light-green-car-door-state-1111.png?v=14",
  };

  // Decode only the door/window views currently needed, not all 20 full-size images.
  const displayGeneration = new URLSearchParams(location.search).get("display");
  const recovering = Number(displayGeneration) > 1;

  const send = (type, value) => {
    if (!bridge || typeof bridge.sendCommand !== "function") return;
    bridge.sendCommand(JSON.stringify({
      source: "vehicle-hmi",
      type,
      value,
      timestamp: Date.now(),
    }));
  };

  const refreshWindowCommandLock = () => {
    const remainingMs = Math.max(0, windowCommandLockEnd - performance.now());
    const locked = remainingMs > 0;
    document.querySelectorAll(vehicleCommandButtonSelector).forEach((button) => {
      button.disabled = locked;
      button.classList.toggle("window-command-locked", locked);
    });

    if (!locked && windowCommandLockTimer) {
      window.clearInterval(windowCommandLockTimer);
      windowCommandLockTimer = null;
    }
  };

  const startWindowCommandLock = (duration = WINDOW_COMMAND_LOCK_MS) => {
    windowCommandLockEnd = performance.now() + duration;
    // 呼叫此函式前，原有車窗狀態、動畫及 CAN send 都已執行完成。
    refreshWindowCommandLock();
    if (!windowCommandLockTimer) {
      windowCommandLockTimer = window.setInterval(refreshWindowCommandLock, 100);
    }
  };

  // 所有側窗與全車窗操作完成原有 click handler 後，鎖住其他車輛指令十秒。
  // 天窗與音樂維持獨立操作。
  document.addEventListener("click", (event) => {
    const button = event.target.closest(vehicleCommandButtonSelector);
    if (!button || button.disabled) return;

    if (performance.now() < windowCommandLockEnd) {
      event.preventDefault();
      event.stopImmediatePropagation();
      refreshWindowCommandLock();
      return;
    }

  }, true);

  const typeChatText = (element, value, container) => {
    if (chatTypewriterTimer) window.clearTimeout(chatTypewriterTimer);
    const characters = Array.from(String(value || ""));
    let index = 0;
    element.textContent = "";
    element.classList.add("typing");
    const tick = () => {
      if (!element.isConnected) return;
      element.textContent += characters[index] || "";
      index += 1;
      container.scrollTop = container.scrollHeight;
      if (index < characters.length) {
        const last = characters[index - 1] || "";
        const delay = /[。！？!?\n]/.test(last) ? 105 : /[，、；：,.]/.test(last) ? 62 : 28;
        chatTypewriterTimer = window.setTimeout(tick, delay);
      } else {
        element.classList.remove("typing");
        chatTypewriterTimer = null;
      }
    };
    tick();
  };

  const renderChat = (messages, animateLatest = true) => {
    const container = document.getElementById("chat-messages");
    if (!container || !Array.isArray(messages)) return;
    vehicleState.chatMessages = messages.slice(-24);
    container.replaceChildren();
    if (!vehicleState.chatMessages.length) {
      const empty = document.createElement("div");
      empty.className = "chat-empty";
      empty.textContent = "喊出喚醒詞後，可詢問故障原因與查修步驟。";
      container.appendChild(empty);
      return;
    }
    vehicleState.chatMessages.forEach((item, index) => {
      const role = ["user", "assistant", "alert"].includes(item.role) ? item.role : "assistant";
      const bubble = document.createElement("div");
      bubble.className = `chat-message ${role}`;
      const label = document.createElement("small");
      label.textContent = role === "user" ? "YOU" : role === "alert" ? "CAN ALERT" : "LLM / RAG";
      const content = document.createElement("span");
      const messageText = String(item.content || "");
      // streaming/streamed：後端已逐字推送 LLM 輸出，直接顯示，不再播放打字動畫。
      const liveText = Boolean(item.streaming || item.streamed);
      const shouldAnimate = animateLatest
        && !liveText
        && index === vehicleState.chatMessages.length - 1
        && (role === "assistant" || role === "alert");
      if (liveText && chatTypewriterTimer && index === vehicleState.chatMessages.length - 1) {
        window.clearTimeout(chatTypewriterTimer);
        chatTypewriterTimer = null;
      }
      if (!shouldAnimate) content.textContent = messageText;
      if (item.streaming) content.classList.add("typing");
      bubble.append(label, content);
      container.appendChild(bubble);
      if (shouldAnimate) typeChatText(content, messageText, container);
    });
    container.scrollTop = container.scrollHeight;
  };

  const updateClock = () => {
    document.getElementById("clock").textContent = new Date().toLocaleTimeString(
      "zh-TW",
      {hour: "2-digit", minute: "2-digit", hour12: false},
    );
  };
  updateClock();
  setInterval(updateClock, 30000);

  const volume = document.getElementById("volume");
  const showVolumeDrawer = () => {
    const drawer = document.getElementById("volume-drawer");
    if (!drawer) return;
    if (volumeDrawerTimer) window.clearTimeout(volumeDrawerTimer);
    drawer.classList.remove("visible");
    void drawer.offsetWidth;
    drawer.classList.add("visible");
    drawer.setAttribute("aria-hidden", "false");
    volumeDrawerTimer = window.setTimeout(() => {
      drawer.classList.remove("visible");
      drawer.setAttribute("aria-hidden", "true");
    }, 2200);
  };
  const setVolume = (value, emit = true, reveal = emit) => {
    const next = Math.max(0, Math.min(100, Number(value)));
    vehicleState.volume = next;
    if (volume) {
      volume.value = String(next);
      volume.style.setProperty("--value", `${next}%`);
    }
    const valueLabel = document.getElementById("volume-value");
    if (valueLabel) valueLabel.textContent = String(next);
    const drawerBar = document.getElementById("volume-drawer-bar");
    if (drawerBar) drawerBar.style.width = `${next}%`;
    if (reveal) showVolumeDrawer();
    if (emit) send("volume.set", next);
  };
  if (volume) {
    setVolume(volume.value, false);
    volume.addEventListener("input", (event) => setVolume(event.target.value));
    document.getElementById("volume-down")?.addEventListener(
      "click",
      () => setVolume(Number(volume.value) - 5),
    );
    document.getElementById("volume-up")?.addEventListener(
      "click",
      () => setVolume(Number(volume.value) + 5),
    );
  }

  const musicPanel = document.getElementById("music-panel");
  const musicTrackPicker = document.getElementById("music-track-picker");
  const musicTrackList = document.getElementById("music-track-list");
  const musicAudio = document.getElementById("music-audio");
  const musicPlay = document.getElementById("music-play");
  const musicProgress = document.getElementById("music-progress");
  const musicHint = document.getElementById("music-hint");
  let musicTracks = [];
  let musicTrackIndex = -1;
  let musicPausedByVoice = false;

  const setMusicTrackList = (opened) => {
    const visible = Boolean(opened) && musicTracks.length > 0;
    musicTrackList.hidden = !visible;
    musicTrackPicker.setAttribute("aria-expanded", String(visible));
  };

  const formatMusicTime = (seconds) => {
    if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
    const whole = Math.floor(seconds);
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
  };
  const cleanTrackName = (name) => String(name || "未知歌曲").replace(/\.[^.]+$/, "");
  const renderMusicTrackList = () => {
    musicTrackList.replaceChildren();
    musicTracks.forEach((track, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "option");
      button.setAttribute("aria-selected", String(index === musicTrackIndex));
      button.classList.toggle("selected", index === musicTrackIndex);
      const number = document.createElement("small");
      number.textContent = String(index + 1).padStart(2, "0");
      const name = document.createElement("span");
      name.textContent = cleanTrackName(track.name);
      button.append(number, name);
      button.addEventListener("click", () => {
        showMusicTrack(index, true);
        setMusicTrackList(false);
      });
      musicTrackList.appendChild(button);
    });
  };
  const updateMusicPlayButton = () => {
    const playing = Boolean(musicAudio.src) && !musicAudio.paused;
    musicPlay.textContent = playing ? "Ⅱ" : "▶";
    musicPlay.setAttribute("aria-label", playing ? "暫停" : "播放");
    musicPanel.classList.toggle("playing", playing);
  };
  const showMusicTrack = (index, autoplay = false) => {
    if (!musicTracks.length) return;
    musicTrackIndex = (index + musicTracks.length) % musicTracks.length;
    const track = musicTracks[musicTrackIndex];
    musicAudio.src = track.url;
    document.getElementById("music-track-index").textContent =
      `${musicTrackIndex + 1} / ${musicTracks.length}`;
    document.getElementById("music-track-name").textContent = cleanTrackName(track.name);
    musicProgress.value = "0";
    document.getElementById("music-current-time").textContent = "0:00";
    document.getElementById("music-duration").textContent = "0:00";
    musicHint.textContent = autoplay ? "正在載入歌曲…" : "歌曲已載入";
    renderMusicTrackList();
    musicAudio.load();
    if (autoplay) {
      musicAudio.play().catch(() => {
        musicHint.textContent = "無法播放此格式，請選擇其他歌曲";
        updateMusicPlayButton();
      });
    }
  };

  const replaceMusicTracks = (tracks, autoplay = false, loadedMessage = "歌曲已載入") => {
    musicTracks = tracks;
    musicTrackIndex = -1;
    if (!musicTracks.length) {
      musicAudio.removeAttribute("src");
      musicAudio.load();
      document.getElementById("music-track-index").textContent = "歌單是空的";
      document.getElementById("music-track-name").textContent = "歌單資料夾沒有歌曲";
      musicHint.textContent = "請將歌曲放入專案的歌單資料夾";
      renderMusicTrackList();
      setMusicTrackList(false);
      updateMusicPlayButton();
      return;
    }
    showMusicTrack(0, autoplay);
    if (!autoplay) musicHint.textContent = loadedMessage;
  };

  musicTrackPicker.addEventListener("click", () => {
    if (!musicTracks.length) {
      musicHint.textContent = "歌單資料夾目前沒有歌曲";
      return;
    }
    setMusicTrackList(musicTrackList.hidden);
  });
  document.addEventListener("click", (event) => {
    if (!musicPanel.contains(event.target)) setMusicTrackList(false);
  });
  musicPlay.addEventListener("click", () => {
    if (!musicTracks.length) {
      musicHint.textContent = "歌單資料夾目前沒有歌曲";
      return;
    }
    if (musicAudio.paused) {
      musicPausedByVoice = false;
      musicAudio.play().catch(() => {
        musicHint.textContent = "播放失敗，請重新選擇歌曲";
      });
    } else {
      musicAudio.pause();
    }
  });
  document.getElementById("music-previous").addEventListener("click", () => {
    if (musicTracks.length) showMusicTrack(musicTrackIndex - 1, true);
  });
  document.getElementById("music-next").addEventListener("click", () => {
    if (musicTracks.length) showMusicTrack(musicTrackIndex + 1, true);
  });
  musicProgress.addEventListener("input", () => {
    if (!Number.isFinite(musicAudio.duration) || musicAudio.duration <= 0) return;
    musicAudio.currentTime = (Number(musicProgress.value) / 1000) * musicAudio.duration;
  });
  musicAudio.addEventListener("play", () => {
    musicHint.textContent = "播放中";
    updateMusicPlayButton();
  });
  musicAudio.addEventListener("pause", updateMusicPlayButton);
  musicAudio.addEventListener("loadedmetadata", () => {
    document.getElementById("music-duration").textContent = formatMusicTime(musicAudio.duration);
  });
  musicAudio.addEventListener("timeupdate", () => {
    const duration = musicAudio.duration;
    const ratio = Number.isFinite(duration) && duration > 0 ? musicAudio.currentTime / duration : 0;
    musicProgress.value = String(Math.round(ratio * 1000));
    document.getElementById("music-current-time").textContent = formatMusicTime(musicAudio.currentTime);
  });
  musicAudio.addEventListener("ended", () => showMusicTrack(musicTrackIndex + 1, true));
  musicAudio.addEventListener("error", () => {
    musicHint.textContent = "歌曲讀取失敗，請確認音訊格式";
    updateMusicPlayButton();
  });

  const lightLabels = {
    off: "車燈關閉",
    low: "近燈開啟",
    high: "遠燈開啟",
    driving: "行車燈開啟",
    brake: "煞車燈開啟",
  };
  const signalLabels = {
    off: "車尾燈待命",
    left: "左轉向燈開啟",
    right: "右轉向燈開啟",
    flash: "閃爍燈",
  };
  const refreshLampControls = () => {
    document.querySelectorAll("#headlights [data-headlight]").forEach((button) => {
      const mode = button.dataset.headlight;
      button.classList.toggle("selected", mode !== "flash" && mode === vehicleState.headlights);
    });
    document.querySelectorAll("#rear-lights [data-tail]").forEach((button) => {
      const mode = button.dataset.tail;
      const selected = mode === "driving"
        ? vehicleState.rearLights === "driving"
        : vehicleState.signals === mode;
      button.classList.toggle("selected", selected);
    });
    const brakeButton = document.getElementById("brake-light-button");
    const brakeActive = vehicleState.rearLights === "brake";
    brakeButton.classList.toggle("selected", brakeActive);
    brakeButton.setAttribute("aria-pressed", String(brakeActive));

    const headLabel = vehicleState.headlights === "off"
      ? "車頭燈關閉"
      : lightLabels[vehicleState.headlights];
    const rearLabel = vehicleState.signals !== "off"
      ? signalLabels[vehicleState.signals]
      : vehicleState.rearLights === "driving"
        ? lightLabels.driving
        : "車尾燈待命";
    document.getElementById("light-status").textContent = headLabel;
    document.getElementById("rear-light-status").textContent = rearLabel;

    const activeLabels = [];
    if (vehicleState.headlights !== "off") activeLabels.push(lightLabels[vehicleState.headlights]);
    if (vehicleState.rearLights !== "off") activeLabels.push(lightLabels[vehicleState.rearLights]);
    document.getElementById("car-light-summary").textContent = `● ${activeLabels.join(" · ") || lightLabels.off}`;
    document.getElementById("car-signal-summary").textContent = vehicleState.signals === "off"
      ? ""
      : `● ${signalLabels[vehicleState.signals]}`;
  };
  const refreshCar = () => {
    const stage = document.getElementById("car-stage");
    ["off", "low", "high", "driving", "brake"].forEach((mode) => stage.classList.remove(`lights-${mode}`));
    ["off", "left", "right"].forEach((mode) => stage.classList.remove(`signal-${mode}`));
    if (vehicleState.headlights !== "off") stage.classList.add(`lights-${vehicleState.headlights}`);
    if (vehicleState.rearLights !== "off") stage.classList.add(`lights-${vehicleState.rearLights}`);
    stage.classList.add(`signal-${vehicleState.signals}`);
  };
  const setHeadlights = (mode, emit = true) => {
    if (!["off", "low", "high"].includes(mode)) return;
    vehicleState.headlights = mode;
    refreshLampControls();
    refreshCar();
    if (emit) send("lights.set", {group: "head", mode});
  };
  const setRearLights = (mode, emit = true) => {
    if (!["off", "driving", "brake"].includes(mode)) return;
    vehicleState.rearLights = mode;
    if (mode !== "off") vehicleState.signals = "off";
    refreshLampControls();
    refreshCar();
    if (emit) send("lights.set", {group: "rear", mode});
  };

  const setSignals = (mode, emit = true) => {
    if (!(mode in signalLabels)) return;
    if (mode === "flash") {
      vehicleState.flashActive = true;
      if (flashTimer) window.clearTimeout(flashTimer);
      document.getElementById("car-stage").classList.remove("headlight-flash");
      void document.getElementById("car-stage").offsetWidth;
      document.getElementById("car-stage").classList.add("headlight-flash");
      document.getElementById("light-status").textContent = "閃爍燈啟動";
      document.getElementById("car-signal-summary").textContent = "● 閃爍燈啟動";
      document.querySelector('#headlights [data-headlight="flash"]').classList.add("selected");
      flashTimer = window.setTimeout(() => {
        vehicleState.flashActive = false;
        document.getElementById("car-stage").classList.remove("headlight-flash");
        document.querySelector('#headlights [data-headlight="flash"]').classList.remove("selected");
        refreshLampControls();
      }, 1200);
      if (emit) send("signals.set", "flash");
      return;
    }
    vehicleState.signals = mode;
    if (mode !== "off") vehicleState.rearLights = "off";
    refreshLampControls();
    refreshCar();
    if (emit) send("signals.set", mode);
  };
  document.querySelectorAll("#headlights [data-headlight]").forEach((button) => {
    button.addEventListener("click", () => {
      const mode = button.dataset.headlight;
      if (mode === "flash") {
        setSignals("flash");
        return;
      }
      setHeadlights(vehicleState.headlights === mode ? "off" : mode);
    });
  });
  document.querySelectorAll('#rear-lights [data-tail="left"], #rear-lights [data-tail="right"]').forEach((button) => {
    button.addEventListener("click", () => {
      const next = vehicleState.signals === button.dataset.value ? "off" : button.dataset.value;
      setSignals(next);
    });
  });
  document.querySelector('#rear-lights [data-tail="driving"]').addEventListener("click", () => {
    setRearLights(vehicleState.rearLights === "driving" ? "off" : "driving");
  });
  document.getElementById("brake-light-button").addEventListener("click", () => {
    setRearLights(vehicleState.rearLights === "brake" ? "off" : "brake");
  });

  const vehicleActionClasses = [
    "window-opening", "window-closing", "door-opening", "door-closing",
    "window-front", "window-rear", "window-both", "view-right", "action-ending",
    "returning-overhead",
  ];
  const showVehicleAction = (action, extraClasses = []) => {
    const stage = document.getElementById("car-stage");
    if (detailTimer) window.clearTimeout(detailTimer);
    stage.classList.remove("detail-view", ...vehicleActionClasses);
    const keepRight = extraClasses.includes("view-right");
    if (keepRight) stage.classList.add("view-right");
    void stage.offsetWidth;
    stage.classList.add("detail-view", action, ...extraClasses);
    detailTimer = window.setTimeout(() => {
      // 同一幀直接以俯視圖取代完整側視圖；側視已隱藏後才解除右側翻轉。
      stage.classList.add("returning-overhead");
      stage.classList.remove("detail-view");
      detailTimer = window.setTimeout(() => {
        stage.classList.remove(...vehicleActionClasses);
        detailTimer = null;
      }, 80);
    }, 4000);
  };

  const sideAssetFor = (windows, rightSide) => {
    const front = windows[rightSide ? 1 : 0] ? "1" : "0";
    const rear = windows[rightSide ? 3 : 2] ? "1" : "0";
    return windowStateAssets[front + rear];
  };

  const prepareStateImage = (image, src) => {
    if (image.getAttribute("src") !== src) image.src = src;
    if (image.complete && image.naturalWidth > 0) return Promise.resolve();
    if (typeof image.decode === "function") return image.decode().catch(() => {});
    return new Promise((resolve) => {
      image.addEventListener("load", resolve, {once: true});
      image.addEventListener("error", resolve, {once: true});
    });
  };

  const showWindowAction = (indices, beforeWindows, afterWindows) => {
    if (!indices.length) return;
    const hasFront = indices.some((index) => index < 2);
    const hasRear = indices.some((index) => index >= 2);
    const position = hasFront && hasRear ? "window-both" : hasFront ? "window-front" : "window-rear";
    const rightOnly = indices.every((index) => index === 1 || index === 3);
    const opening = indices.some((index) => !beforeWindows[index] && afterWindows[index]);
    const beforeImage = document.querySelector(".side-state-before");
    const afterImage = document.querySelector(".side-state-after");
    const token = ++windowAnimationToken;
    const beforeReady = prepareStateImage(beforeImage, sideAssetFor(beforeWindows, rightOnly));
    const afterReady = prepareStateImage(afterImage, sideAssetFor(afterWindows, rightOnly));
    document.getElementById("car-stage").dataset.windows = afterWindows.map(Number).join("");
    Promise.all([beforeReady, afterReady]).then(() => {
      // 快速連按時只播放最後一次狀態，避免舊圖片短暫閃回。
      if (token !== windowAnimationToken) return;
      showVehicleAction(opening ? "window-opening" : "window-closing", [position, ...(rightOnly ? ["view-right"] : [])]);
    });
  };

  const setWindow = (row, isOpen, emit = true, animate = true) => {
    const id = row.dataset.window;
    const previous = id === "sunroof"
      ? vehicleState.sunroof
      : vehicleState.windows[Number(id)];
    const beforeWindows = vehicleState.windows.slice();
    row.querySelectorAll("button").forEach((button) => {
      button.classList.toggle("selected", String(Boolean(isOpen)) === button.dataset.open);
    });
    const status = row.querySelector("small");
    status.textContent = isOpen ? "目前已開" : "目前已關";
    status.classList.toggle("open", Boolean(isOpen));
    if (id !== "sunroof") {
      vehicleState.windows[Number(id)] = Boolean(isOpen);
      row.dataset.state = isOpen ? "open" : "closed";
      if (animate && previous !== Boolean(isOpen)) {
        showWindowAction([Number(id)], beforeWindows, vehicleState.windows.slice());
      }
    } else {
      vehicleState.sunroof = Boolean(isOpen);
      row.dataset.state = isOpen ? "open" : "closed";
      document.getElementById("car-stage").classList.toggle("sunroof-open", vehicleState.sunroof);
    }
    if (!emit) return;
    if (id === "sunroof") send("sunroof.set", isOpen);
    else send(`window.${id}.set`, isOpen);
  };
  document.querySelectorAll(".window-row").forEach((row) => {
    row.querySelectorAll("button").forEach((button) => {
      button.addEventListener("click", () => {
        // 必須先保留原流程：更新「目前已開／已關」、播放動畫並送出 CAN。
        setWindow(row, button.dataset.open === "true");
        if (row.dataset.window !== "sunroof") startWindowCommandLock();
      });
    });
  });
  const setAllWindows = (isOpen) => {
    const beforeWindows = vehicleState.windows.slice();
    // 全車窗 CAN 仍會控制實車，但左前車窗模型依要求永遠顯示關閉。
    vehicleState.windows = [false, Boolean(isOpen), Boolean(isOpen), Boolean(isOpen)];
    [1, 2, 3].forEach((index) => {
      const row = document.querySelector(`.window-row[data-window="${index}"]`);
      if (row) setWindow(row, Boolean(isOpen), false, false);
    });
    const changed = [1, 2, 3].filter(
      (index) => beforeWindows[index] !== vehicleState.windows[index],
    );
    showWindowAction(changed, beforeWindows, vehicleState.windows.slice());
    send("windows.all.set", Boolean(isOpen));
  };
  document.querySelectorAll("[data-all-windows]").forEach((button) => {
    button.addEventListener("click", () => {
      // 全車窗同樣先更新畫面、播放動畫並送出 CAN，最後才鎖十秒。
      setAllWindows(button.dataset.allWindows === "open");
      startWindowCommandLock();
    });
  });
  const waveform = document.getElementById("waveform");
  const bars = Array.from({length: 34}, (_, index) => {
    const bar = document.createElement("i");
    bar.style.height = `${7 + ((index * 7) % 9)}px`;
    waveform.appendChild(bar);
    return bar;
  });
  const animateWaveform = (time) => {
    bars.forEach((bar, index) => {
      const movement = Math.abs(Math.sin(time / 190 + index * 0.63));
      bar.style.height = `${7 + movement * 35}px`;
    });
    waveformFrame = requestAnimationFrame(animateWaveform);
  };
  const setListening = (active) => {
    vehicleState.listening = Boolean(active);
    if (vehicleState.listening && musicAudio && !musicAudio.paused) {
      musicPausedByVoice = true;
      musicAudio.pause();
      musicHint.textContent = "語音收音中，音樂已暫停";
    } else if (!vehicleState.listening && musicPausedByVoice) {
      musicHint.textContent = "收音完成，按播放繼續";
    }
    document.getElementById("voice-panel").classList.toggle("listening", vehicleState.listening);
    if (waveformFrame) cancelAnimationFrame(waveformFrame);
    waveformFrame = null;
    if (vehicleState.listening) {
      waveformFrame = requestAnimationFrame(animateWaveform);
    } else {
      bars.forEach((bar, index) => {
        bar.style.height = `${7 + ((index * 7) % 9)}px`;
      });
    }
  };

  document.getElementById("mic").addEventListener("click", () => {
    send("voice.trigger", true);
  });

  const applyState = (patch, animateTransient = true) => {
    if (!patch || typeof patch !== "object") return;
    if ("connected" in patch) {
      const connected = Boolean(patch.connected);
      vehicleState.connected = connected;
      document.querySelector(".mode").classList.toggle("connected", connected);
      document.getElementById("bridge-status").textContent = connected
        ? "主程式已連線"
        : "主程式未連線";
    }
    if ("volume" in patch && Number(patch.volume) !== vehicleState.volume) {
      setVolume(patch.volume, false, animateTransient);
    }
    if ("headlights" in patch) setHeadlights(String(patch.headlights), false);
    if ("rearLights" in patch) setRearLights(String(patch.rearLights), false);
    if ("lights" in patch && !("headlights" in patch) && !("rearLights" in patch)) {
      const legacyMode = String(patch.lights);
      if (["low", "high"].includes(legacyMode)) setHeadlights(legacyMode, false);
      else if (["driving", "brake"].includes(legacyMode)) setRearLights(legacyMode, false);
      else if (legacyMode === "off") {
        setHeadlights("off", false);
        setRearLights("off", false);
      }
    }
    if ("signals" in patch) setSignals(String(patch.signals), false);
    if (Array.isArray(patch.windows)) {
      const beforeWindows = vehicleState.windows.slice();
      const changed = [];
      patch.windows.slice(0, 4).forEach((value, index) => {
        const row = document.querySelector(`.window-row[data-window="${index}"]`);
        const nextOpen = index === 0 ? false : Number(value) > 0 || value === true;
        if (vehicleState.windows[index] !== nextOpen) {
          changed.push(index);
        }
        vehicleState.windows[index] = nextOpen;
        if (row) setWindow(row, nextOpen, false, false);
      });
      if (recovering && !animateTransient) {
        // Restore the current glass positions without replaying a previous motion.
        document.getElementById("car-stage").dataset.windows = vehicleState.windows.map(Number).join("");
      } else {
        showWindowAction(changed, beforeWindows, vehicleState.windows.slice());
      }
    }
    if ("sunroof" in patch) {
      const row = document.querySelector('.window-row[data-window="sunroof"]');
      if (row) setWindow(row, Boolean(patch.sunroof), false);
    }
    if ("listening" in patch) setListening(patch.listening);
    if ("processing" in patch) vehicleState.processing = Boolean(patch.processing);
    if ("voiceHeading" in patch) document.getElementById("voice-title").textContent = patch.voiceHeading;
    if ("voiceMessage" in patch) document.getElementById("voice-message").textContent = patch.voiceMessage;
    if ("voiceTip" in patch) document.querySelector(".voice-tip span").textContent = patch.voiceTip;
    if (Array.isArray(patch.chatMessages)) renderChat(patch.chatMessages, animateTransient);
    if ("canConnected" in patch) {
      const online = Boolean(patch.canConnected);
      vehicleState.canConnected = online;
      const status = document.getElementById("can-status");
      status.textContent = online ? "CAN 已連線" : "CAN 未連線";
      status.classList.toggle("online", online);
    }
    if ("batteryPower" in patch && patch.batteryPower != null) {
      const power = Math.max(0, Math.min(100, Number(patch.batteryPower)));
      vehicleState.batteryPower = power;
      document.getElementById("battery-value").textContent = `${power.toFixed(1)}%`;
      document.getElementById("battery-bar").style.width = `${power}%`;
    }
    if ("batteryTemp" in patch && patch.batteryTemp != null) {
      vehicleState.batteryTemp = Number(patch.batteryTemp);
      document.getElementById("battery-temp").textContent = vehicleState.batteryTemp.toFixed(1);
    }
    if ("vehicleSpeed" in patch && patch.vehicleSpeed != null) {
      vehicleState.vehicleSpeed = Number(patch.vehicleSpeed);
      document.getElementById("speed-value").textContent = vehicleState.vehicleSpeed.toFixed(1);
    }
    if (patch.doors && typeof patch.doors === "object") {
      const names = {frontLeft: "左前", frontRight: "右前", rearLeft: "左後", rearRight: "右後"};
      const openDoors = [];
      Object.entries(names).forEach(([key, label]) => {
        const isOpen = Boolean(patch.doors[key]);
        vehicleState.doors[key] = isOpen;
        document.getElementById("car-stage").dataset[key] = isOpen ? "open" : "closed";
        const badgeId = `door-${key.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}`;
        const badge = document.getElementById(badgeId);
        if (badge) {
          badge.textContent = `${label}門：${isOpen ? "開" : "關"}`;
          badge.classList.toggle("open", isOpen);
        }
        if (isOpen) openDoors.push(label);
      });
      const summary = document.getElementById("door-summary");
      summary.textContent = openDoors.length ? `${openDoors.join("、")}門開啟` : "所有車門關閉";
      summary.classList.toggle("door-warning", openDoors.length > 0);
      const topView = document.getElementById("car-top-view");
      const doorStateKey = Object.keys(names)
        .map((key) => vehicleState.doors[key] ? "1" : "0")
        .join("");
      const nextDoorImage = doorStateAssets[doorStateKey];
      if (topView.getAttribute("src") !== nextDoorImage) topView.src = nextDoorImage;
    }
    if (patch.vehicleAlert && typeof patch.vehicleAlert === "object") {
      const panel = document.getElementById("voice-panel");
      panel.classList.add("vehicle-alert");
      window.setTimeout(() => panel.classList.remove("vehicle-alert"), 15000);
    }
  };

  if (window.qt && window.QWebChannel) {
    new QWebChannel(qt.webChannelTransport, (channel) => {
      bridge = channel.objects.vehicleBridge;
      bridge.stateChanged.connect((rawPatch) => {
        try { applyState(JSON.parse(rawPatch)); } catch (_) { /* ignore malformed state */ }
      });
      bridge.getState((rawState) => {
        try {
          const initial = JSON.parse(rawState);
          applyState(initial, false);
          if (initial._windowLockMs > 0) startWindowCommandLock(initial._windowLockMs);
          document.documentElement.dataset.hmiReady = displayGeneration || "local";
        } catch (error) {
          console.error("[HMI] 初始化車況失敗", error);
        }
      });
      if (typeof bridge.getMusicLibrary === "function") {
        bridge.getMusicLibrary((rawLibrary) => {
          try {
            const library = JSON.parse(rawLibrary);
            const tracks = Array.isArray(library)
              ? library.filter((track) => track && track.name && track.url)
              : [];
            replaceMusicTracks(tracks, false, `已載入 ${tracks.length} 首專案歌曲`);
          } catch (_) {
            musicHint.textContent = "專案歌單讀取失敗";
          }
        });
      }
    });
  } else {
    applyState({connected: false, voiceTip: "QWebChannel 尚未連線"});
  }

  window.addEventListener("beforeunload", () => {
    if (waveformFrame) cancelAnimationFrame(waveformFrame);
    if (volumeDrawerTimer) window.clearTimeout(volumeDrawerTimer);
    if (chatTypewriterTimer) window.clearTimeout(chatTypewriterTimer);
  });
})();
