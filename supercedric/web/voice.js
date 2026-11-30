import { microphoneConstraints, microphoneError, microphoneSetupKey, systemMicrophoneBlock } from "./microphone.js";

export class VoicePanel {
  constructor({ button, status, audio, api, submit, proposal, render, report, change }) {
    Object.assign(this, { button, status, audio, api, submit, proposal, render, report, change });
    this.call = null;
    this.revision = 0;
    button.addEventListener("click", () => this.call ? this.stop() : this.start());
    window.addEventListener("pagehide", () => this.stop({ leaveSetupOpen: true }));
    audio.addEventListener("ended", () => {
      const call = this.call;
      if (!audio.ended || !call?.speech?.url || audio.currentSrc !== call.speech.url) return;
      this.clearSpeech(call);
      if (!call.turn) this.setStatus("Listening");
    });
  }

  get busy() {
    return Boolean(this.call?.turn);
  }

  setStatus(text) {
    this.status.textContent = text;
    this.button.textContent = this.call ? "Stop voice" : "Start voice";
    this.button.setAttribute("aria-pressed", String(Boolean(this.call)));
    this.change();
  }

  async start() {
    const call = { id: crypto.randomUUID(), signals: Promise.resolve(), turn: null, speech: null };
    this.call = call;
    this.report(null);
    this.setStatus("Requesting microphone");
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Microphone access is unavailable in this panel.");
      const media = await this.captureMicrophone(call);
      if (this.call !== call) {
        media?.getTracks().forEach((track) => track.stop());
        return;
      }
      call.media = media;
      this.setStatus("Connecting voice");
      const peer = call.peer = new RTCPeerConnection();
      peer.addTrack(media.getAudioTracks()[0], media);
      peer.addEventListener("connectionstatechange", () => {
        if (this.call === call && peer.connectionState === "failed") this.fail("Voice disconnected. Start it again to reconnect.");
      });
      const channel = call.channel = peer.createDataChannel("oai-events");
      call.connectTimer = setTimeout(() => {
        if (this.call === call) this.fail("The voice connection timed out. Try again or continue by text.");
      }, 25000);
      channel.addEventListener("open", () => {
        if (this.call !== call) return;
        clearTimeout(call.connectTimer);
        this.setStatus("Listening");
      });
      channel.addEventListener("close", () => {
        if (this.call === call) this.fail("Voice disconnected. Start it again to reconnect.");
      });
      channel.addEventListener("message", ({ data }) => {
        if (this.call === call) this.onEvent(call, JSON.parse(data));
      });

      const offer = await peer.createOffer();
      await peer.setLocalDescription(offer);
      const answer = await this.api("connect", { connection_id: call.id, sdp: peer.localDescription.sdp });
      if (this.call !== call) {
        this.api("disconnect", { connection_id: call.id }, { keepalive: true }).catch(() => {});
        return;
      }
      await peer.setRemoteDescription({ type: "answer", sdp: answer.sdp });
    } catch (error) {
      if (this.call !== call) return;
      this.fail(microphoneError(error));
    }
  }

  async captureMicrophone(call) {
    try {
      return await navigator.mediaDevices.getUserMedia(microphoneConstraints);
    } catch (error) {
      if (this.call !== call) return null;
      if (error.name !== "NotAllowedError" || systemMicrophoneBlock(error) || !globalThis.chrome?.tabs) throw error;
    }

    // The side panel can use an existing grant. A regular extension tab can display the permission prompt.
    this.setStatus("Allow the microphone in the setup tab");
    const url = new URL(chrome.runtime.getURL("microphone.html"));
    url.searchParams.set("request", call.id);
    const tab = await chrome.tabs.create({ url: url.href });
    if (this.call !== call) {
      await chrome.tabs.remove(tab.id).catch(() => {});
      return null;
    }
    const returned = await new Promise((resolve) => {
      const finish = (completed) => {
        chrome.tabs.onRemoved.removeListener(onRemoved);
        call.cancelSetup = null;
        resolve(completed);
      };
      const onRemoved = (tabId) => {
        if (tabId === tab.id) finish(true);
      };
      call.cancelSetup = (leaveOpen) => {
        finish(false);
        if (!leaveOpen) chrome.tabs.remove(tab.id).catch(() => {});
      };
      chrome.tabs.onRemoved.addListener(onRemoved);
    });
    if (!returned || this.call !== call) return null;

    const key = microphoneSetupKey(call.id);
    const result = await chrome.storage.session.get(key);
    await chrome.storage.session.remove(key);
    if (this.call !== call) return null;
    if (!result[key]) throw new Error("Microphone setup closed. Select Start voice to try again.");
    return navigator.mediaDevices.getUserMedia(microphoneConstraints);
  }

  stop({ leaveSetupOpen = false } = {}) {
    const call = this.call;
    if (!call) return;
    this.call = null;
    this.revision += 1;
    this.audio.muted = true;
    this.clearSpeech(call);
    clearTimeout(call.connectTimer);
    clearTimeout(call.turn?.timer);
    call.cancelSetup?.(leaveSetupOpen);
    call.media?.getTracks().forEach((track) => track.stop());
    call.channel?.close();
    call.peer?.close();
    this.api("disconnect", { connection_id: call.id }, { keepalive: true }).catch(() => {});
    this.setStatus("Voice off");
  }

  fail(message) {
    this.stop();
    this.report(message);
  }

  clearSpeech(call) {
    const speech = call?.speech;
    if (!speech) return;
    call.speech = null;
    speech.controller.abort();
    this.audio.pause();
    if (speech.url) {
      this.audio.removeAttribute("src");
      this.audio.load();
      URL.revokeObjectURL(speech.url);
    }
  }

  interruptPlayback() {
    this.revision += 1;
    const call = this.call;
    this.audio.muted = true;
    this.clearSpeech(call);
    if (call?.channel?.readyState === "open" && !call.turn) this.setStatus("Listening");
    return this.revision;
  }

  async speak(replyNumber, revision) {
    const call = this.call;
    if (!replyNumber || this.revision !== revision || call?.turn || call?.channel?.readyState !== "open") return;
    this.clearSpeech(call);
    const speech = call.speech = { controller: new AbortController(), url: null };
    const current = () => this.call === call && this.revision === revision && call.speech === speech;
    this.setStatus("Preparing spoken reply");
    try {
      const audio = await this.api("speech", { connection_id: call.id, reply_number: replyNumber }, {
        signal: speech.controller.signal,
      });
      if (!current()) return;
      speech.url = URL.createObjectURL(audio);
      this.audio.src = speech.url;
      this.audio.muted = false;
      await this.audio.play();
      if (current()) this.setStatus("Speaking");
    } catch (error) {
      if (!current()) return;
      this.clearSpeech(call);
      this.setStatus("Listening");
      if (error.status !== 409) this.report("The spoken reply couldn’t play. The full response is in the transcript.");
    }
  }

  onEvent(call, event) {
    switch (event.type) {
      case "input_audio_buffer.speech_started":
        this.beginSpeech(call, event.item_id);
        break;
      case "input_audio_buffer.speech_stopped":
        if (call.turn?.turn_id === event.item_id) this.setStatus("Transcribing");
        break;
      case "conversation.item.input_audio_transcription.completed":
        this.finishSpeech(call, event.item_id, event.transcript);
        break;
      case "conversation.item.input_audio_transcription.failed":
        this.finishSpeech(call, event.item_id, "");
        break;
      case "error":
        this.report("Voice had a problem. You can continue by text or restart voice.");
        break;
    }
  }

  beginSpeech(call, turnId) {
    if (!turnId || call.turn?.turn_id === turnId) return;
    clearTimeout(call.turn?.timer);
    const turn = { connection_id: call.id, turn_id: turnId, proposalId: this.proposal() };
    call.turn = turn;
    turn.revision = this.interruptPlayback();
    this.report(null);
    this.setStatus("Hearing you");
    turn.started = call.signals = call.signals.catch(() => {}).then(() => this.api("turn", {
      connection_id: call.id, turn_id: turnId, action: "begin",
    }));
    turn.started.catch(() => {
      if (this.call === call && call.turn === turn) this.fail("Voice could not reach the CRM session. Start voice again.");
    });
    turn.timer = setTimeout(() => this.finishSpeech(call, turnId, ""), 30000);
  }

  async finishSpeech(call, turnId, transcript) {
    if (this.call !== call || call.turn?.turn_id !== turnId || call.turn.finishing) return;
    const turn = call.turn;
    turn.finishing = true;
    clearTimeout(turn.timer);
    const text = transcript.trim();
    try {
      await turn.started;
      if (this.call !== call || call.turn !== turn) return;
      const token = { connection_id: call.id, turn_id: turnId };
      if (!text || text.length > 1000) {
        await this.api("turn", { ...token, action: "discard" });
        if (this.call === call && call.turn === turn) this.report("I couldn’t use that transcript. Try a short request or use chat.");
        return;
      }
      this.setStatus("Processing speech");
      const data = await this.submit(text, turn.proposalId, token);
      if (this.call !== call || call.turn !== turn) return;
      call.turn = null;
      this.setStatus("Listening");
      this.render(data);
      this.speak(data.reply_number, turn.revision);
    } catch (error) {
      if (this.call === call && call.turn === turn) this.fail(error.message);
    } finally {
      if (this.call === call && call.turn === turn) {
        call.turn = null;
        this.setStatus("Listening");
      }
    }
  }
}
