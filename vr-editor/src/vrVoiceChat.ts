/**
 * Multi-User VR WebRTC Voice Chat (Mesh Audio) + Scannable QR Code SVG Helper.
 * Uses the existing PlanReader VR Studio HTTPS server for lightweight SDP/ICE signaling
 * so Builder + 2+ Clients can talk live inside Quest 3 headsets on local Wi-Fi.
 */

export interface VoiceSignalMessage {
  from: string;
  to: string;
  kind: "offer" | "answer" | "ice";
  data: unknown;
}

export class WebRtcVoiceRoom {
  private readonly room: string;
  private readonly peerId: string;
  private localStream: MediaStream | null = null;
  private readonly pcs = new Map<string, RTCPeerConnection>();
  private readonly audioEls = new Map<string, HTMLAudioElement>();
  private pollTimer: number | null = null;
  private muted = false;
  private active = false;

  constructor(room: string, peerId: string) {
    this.room = room;
    this.peerId = peerId;
  }

  isActive(): boolean {
    return this.active;
  }

  isMuted(): boolean {
    return this.muted;
  }

  async start(remotePeerIds: readonly string[]): Promise<boolean> {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia || typeof RTCPeerConnection === "undefined") {
      return false;
    }
    this.localStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    this.active = true;
    this.muted = false;
    for (const remoteId of remotePeerIds) {
      if (remoteId !== this.peerId && this.peerId < remoteId) {
        await this.connectToPeer(remoteId, true);
      }
    }
    this.pollTimer = window.setInterval(() => {
      void this.pollSignals();
    }, 650);
    return true;
  }

  async syncPeers(remotePeerIds: readonly string[]): Promise<void> {
    if (!this.active) return;
    const activeSet = new Set(remotePeerIds.filter(id => id !== this.peerId));
    for (const id of [...this.pcs.keys()]) {
      if (!activeSet.has(id)) {
        this.pcs.get(id)?.close();
        this.pcs.delete(id);
        const el = this.audioEls.get(id);
        if (el) {
          el.srcObject = null;
          this.audioEls.delete(id);
        }
      }
    }
    for (const id of activeSet) {
      if (!this.pcs.has(id) && this.peerId < id) {
        await this.connectToPeer(id, true);
      }
    }
  }

  setMuted(nextMuted: boolean): void {
    this.muted = nextMuted;
    if (this.localStream) {
      for (const track of this.localStream.getAudioTracks()) {
        track.enabled = !nextMuted;
      }
    }
  }

  stop(): void {
    this.active = false;
    if (this.pollTimer !== null) {
      window.clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
    for (const pc of this.pcs.values()) pc.close();
    this.pcs.clear();
    for (const el of this.audioEls.values()) el.srcObject = null;
    this.audioEls.clear();
    if (this.localStream) {
      for (const t of this.localStream.getTracks()) t.stop();
      this.localStream = null;
    }
  }

  private async connectToPeer(remoteId: string, initiator: boolean): Promise<RTCPeerConnection> {
    const existing = this.pcs.get(remoteId);
    if (existing) return existing;
    const pc = new RTCPeerConnection({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });
    this.pcs.set(remoteId, pc);
    if (this.localStream) {
      for (const track of this.localStream.getTracks()) {
        pc.addTrack(track, this.localStream);
      }
    }
    pc.onicecandidate = ev => {
      if (ev.candidate) {
        void this.sendSignal({ from: this.peerId, to: remoteId, kind: "ice", data: ev.candidate.toJSON() });
      }
    };
    pc.ontrack = ev => {
      if (typeof Audio === "undefined") return;
      let audio = this.audioEls.get(remoteId);
      if (!audio) {
        audio = new Audio();
        audio.autoplay = true;
        this.audioEls.set(remoteId, audio);
      }
      audio.srcObject = ev.streams[0] ?? new MediaStream([ev.track]);
      void audio.play().catch(() => {});
    };
    if (initiator) {
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await this.sendSignal({ from: this.peerId, to: remoteId, kind: "offer", data: offer });
    }
    return pc;
  }

  private async sendSignal(msg: VoiceSignalMessage): Promise<void> {
    await fetch(`/api/vr-studio/session/${encodeURIComponent(this.room)}/signal`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg),
    }).catch(() => {});
  }

  private async pollSignals(): Promise<void> {
    if (!this.active) return;
    try {
      const res = await fetch(
        `/api/vr-studio/session/${encodeURIComponent(this.room)}/signals?peerId=${encodeURIComponent(this.peerId)}`,
      );
      if (!res.ok) return;
      const payload = (await res.json()) as { signals?: VoiceSignalMessage[] };
      for (const sig of payload.signals ?? []) {
        if (!sig.from || sig.from === this.peerId) continue;
        const pc = await this.connectToPeer(sig.from, false);
        if (sig.kind === "offer" && sig.data) {
          await pc.setRemoteDescription(new RTCSessionDescription(sig.data as RTCSessionDescriptionInit));
          const answer = await pc.createAnswer();
          await pc.setLocalDescription(answer);
          await this.sendSignal({ from: this.peerId, to: sig.from, kind: "answer", data: answer });
        } else if (sig.kind === "answer" && sig.data) {
          await pc.setRemoteDescription(new RTCSessionDescription(sig.data as RTCSessionDescriptionInit));
        } else if (sig.kind === "ice" && sig.data) {
          await pc.addIceCandidate(new RTCIceCandidate(sig.data as RTCIceCandidateInit)).catch(() => {});
        }
      }
    } catch {
      // Transient LAN poll drop ignored
    }
  }
}

/** Build a local server QR-code URL (or SVG) for instant Quest 3 camera scanning. */
export function buildServerQrImageUrl(targetUrl: string): string {
  return `/api/vr-studio/qr.svg?data=${encodeURIComponent(targetUrl)}`;
}
