# Privacy Policy — Mama Voice Assistant (`desktop-voice-agent`)

*Last updated: December 25, 2026*

**Mama Voice Assistant** is an open-source, local-first Windows desktop application maintained by **Omkar Sunil Gangurde**.

## 1. Local-First Data Storage
- **No developer servers or telemetry:** This application does **not** transmit analytics, diagnostics, audio recordings, transcripts, notes, reminders, or usage statistics to the developer or any third-party tracking service.
- **Local storage only:** Preferences, chat history, notes, reminders, memories, and performance metrics are stored locally on your PC in `%LOCALAPPDATA%\VoiceAgentDesktop\config.sqlite`. You can clear this database at any time from the Analytics page.
- **API keys:** Any optional API keys you enter (**Google Gemini**, **Serper**, **Tavily**) are stored exclusively in **Windows Credential Manager (`WinVaultKeyring`)** and are never written to plain-text files or sent to the developer.

## 2. Voice & Microphone Processing
- Wake-word detection (`silero-vad`) and speech-to-text (`Faster-Whisper`) run **locally on your computer**. Raw microphone audio is processed in memory and is not permanently saved or uploaded by this app.

## 3. Optional Third-Party Services (User-Configured)
If you choose to enable online features, requests are sent directly from your PC to the provider you select:
- **Google Gemini API** (only when using your own API key and cloud/hybrid escalation) — [Google Privacy Policy](https://policies.google.com/privacy)
- **Serper / Tavily / DuckDuckGo** (only for explicit live web/news searches; private/sensitive prompts stay strictly local on Ollama)
- **Microsoft Edge-TTS** (online neural voices; falls back offline to local Piper ONNX voices)

## 4. Browser Extension (`Mama Media Bridge`)
- The optional companion Chrome/Edge extension communicates **only over loopback (`ws://127.0.0.1:8000`)** with the local Mama sidecar running on your PC. It never sends browsing or media history over the internet.

## 5. Contact
For privacy questions or security reports, open an issue at [github.com/OmkarGangurde/desktop-voice-agent/issues](https://github.com/OmkarGangurde/desktop-voice-agent/issues).
