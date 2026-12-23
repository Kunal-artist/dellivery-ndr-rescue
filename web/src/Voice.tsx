import { useEffect, useRef, useState } from 'react';
import { Phone, PhoneOff, PhoneIncoming, AudioLines } from 'lucide-react';
import { api, langs, type Chat, type VoiceCall } from './data';
import './voice.css';

const chime = new URL('./voice/ring.mp3', import.meta.url).href;
const audio = {
  en: new URL('./voice/en.mp3', import.meta.url).href,
  hinglish: new URL('./voice/hinglish.mp3', import.meta.url).href,
  hi: new URL('./voice/hi.mp3', import.meta.url).href,
  ta: new URL('./voice/ta.mp3', import.meta.url).href,
};
const copy = {
  en: [
    'Incoming voice call',
    'Answer',
    'Decline',
    'Choose another time in chat',
    'Request an operator',
    'Stop messages',
    'End call',
    'Delivery help',
    'Could not connect. Try again.',
  ],
  hinglish: [
    'Delivery ka call',
    'Uthayein',
    'Mana karein',
    'Chat mein naya time chunein',
    'Team se baat karein',
    'Messages band karein',
    'Call kaatein',
    'Delivery help',
    'Call connect nahi hua. Phir koshish karein.',
  ],
  hi: [
    'डिलीवरी कॉल',
    'उठाएँ',
    'अस्वीकार करें',
    'चैट में नया समय चुनें',
    'टीम से बात करें',
    'संदेश बंद करें',
    'कॉल समाप्त करें',
    'डिलीवरी सहायता',
    'कॉल नहीं लगा। फिर कोशिश करें।',
  ],
  ta: [
    'அழைப்பு வருகிறது',
    'ஏற்கவும்',
    'நிராகரி',
    'புதிய நேரத்தைத் தேர்வு செய்க',
    'குழுவிடம் பேசுக',
    'செய்திகளை நிறுத்து',
    'அழைப்பை முடி',
    'விநியோக உதவி',
    'மீண்டும் முயற்சிக்கவும்.',
  ],
};

export function Voice({
  call,
  languages,
  token,
  accept,
  refresh,
  stop,
}: {
  call: VoiceCall;
  languages?: Chat['languages'];
  token: string;
  accept: (chat: Chat) => void;
  refresh: () => void;
  stop: () => void;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  const player = useRef<HTMLAudioElement>(null);
  const [language, setLanguage] = useState(call.lang);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [expired, setExpired] = useState(false);
  const ringing = call.status === 'ringing';
  const t = copy[language];

  useEffect(() => {
    const el = modal.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  useEffect(() => {
    const audioElement = player.current;
    return () => audioElement?.pause();
  }, [ringing, language, expired]);
  useEffect(() => {
    setExpired(false);
    const timeout = setTimeout(
      () => setExpired(true),
      Math.max(0, call.expires * 1000 - Date.now()),
    );
    return () => clearTimeout(timeout);
  }, [call.expires]);
  async function choose(action: string) {
    if (busy) return;
    player.current?.pause();
    if (action === 'stop') {
      stop();
      return;
    }
    setBusy(true);
    setFailed(false);
    try {
      accept(await api<Chat>('chat/call', { text: action, lang: language }, token));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
      refresh();
    }
  }
  if (expired) return null;
  return (
    <dialog
      className="voice-modal"
      ref={modal}
      aria-label="Dellivery voice call"
      onKeyDown={(e) => {
        if (
          !ringing &&
          !(e.target instanceof HTMLSelectElement) &&
          !(e.target instanceof HTMLAudioElement) &&
          ['1', '2', '0'].includes(e.key)
        ) {
          e.preventDefault();
          void choose(e.key === '1' ? 'reschedule' : e.key === '2' ? 'operator' : 'stop');
        }
      }}
      onCancel={(e) => {
        e.preventDefault();
        void choose(ringing ? 'decline' : 'end');
      }}
    >
      <div className="voice-inner">
        <div className="caller">
          {ringing ? <PhoneIncoming size={30} /> : <AudioLines size={30} />}
        </div>
        <h2>Dellivery</h2>
        <p aria-live="polite">{ringing ? t[0] : t[7]}</p>
        <select
          aria-label="Voice language"
          value={language}
          onChange={(e) => setLanguage(e.target.value as VoiceCall['lang'])}
        >
          {(languages ?? Object.keys(audio)).map((key) => (
            <option key={key} value={key}>
              {langs[key]}
            </option>
          ))}
        </select>
        {ringing ? (
          <div className="call-buttons">
            <audio key="ring" autoPlay loop ref={player} src={chime} />
            <button disabled={busy} onClick={() => choose('decline')}>
              <PhoneOff />
              {t[2]}
            </button>
            <button disabled={busy} onClick={() => choose('answer')}>
              <Phone />
              {t[1]}
            </button>
          </div>
        ) : (
          <>
            <audio
              controls
              autoPlay
              ref={player}
              key={language}
              src={audio[language]}
              onError={() => setFailed(true)}
            />
            {['reschedule', 'operator', 'stop'].map((action, i) => (
              <button disabled={busy} key={action} onClick={() => choose(action)}>
                <b>{[1, 2, 0][i]}</b>
                {t[i + 3]}
              </button>
            ))}
            <button disabled={busy} className="hang-up" onClick={() => choose('end')}>
              <PhoneOff size={18} />
              {t[6]}
            </button>
          </>
        )}
        {failed && <div role="alert">{t[8]}</div>}
      </div>
    </dialog>
  );
}
