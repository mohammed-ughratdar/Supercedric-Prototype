export const microphoneConstraints = { audio: { echoCancellation: true, noiseSuppression: true } };

export function systemMicrophoneBlock(error) {
  return error.name === "NotAllowedError" && /by system|by the operating system|system permission/i.test(error.message);
}

export function microphoneError(error) {
  if (systemMicrophoneBlock(error)) {
    const platform = navigator.userAgentData?.platform || navigator.platform;
    if (/mac/i.test(platform)) {
      return "macOS blocked microphone access for Google Chrome for Testing. Allow it in System Settings → Privacy & Security → Microphone, then try again.";
    }
    return "The operating system blocked microphone access. Allow microphone access for Chromium in system settings, then try again.";
  }
  if (error.name === "NotAllowedError") return "Chromium still needs permission to use the microphone for Supercedric.";
  if (error.name === "NotFoundError") return "No microphone is available. Connect an input device or continue by text.";
  if (error.name === "NotReadableError") return "Chromium found the microphone but couldn’t start it. Check the selected input and system microphone settings.";
  return error.message;
}

export async function microphonePermission() {
  try {
    return (await navigator.permissions.query({ name: "microphone" })).state;
  } catch {
    return "unknown";
  }
}

export function microphoneSetupKey(requestId) {
  return `microphone-setup:${requestId}`;
}
