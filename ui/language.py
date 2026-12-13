import streamlit as st
from utils.i18n import translate


def tr(text):
    return translate(text, st.session_state.get("language", "en"))


_speech = st.components.v2.component(
    "agrisense_speech", html='<button type="button"></button>',
    css="button{font:inherit;color:#214d37;border:1px solid #b9c8b4;border-radius:2em;padding:.4em 1em;background:#fbfaf4}",
    js="""export default function({parentElement, data}) {
      const button = parentElement.querySelector('button');
      button.textContent = data.label;
      button.disabled = !window.speechSynthesis;
      button.onclick = () => {
        const utterance = new SpeechSynthesisUtterance(data.text);
        utterance.lang = data.language;
        speechSynthesis.cancel();
        speechSynthesis.speak(utterance);
      };
      return () => { button.onclick = null; };
    }""",
)


def listen(text, key, language):
    _speech(key=key, data={"text": text, "language": language, "label": tr("Listen")})
