// Fake mode only: which playlist a link names, as discjockey/sources/*.py `recognise` and `canonical_link` say it
// (the engine's rule: a link no source recognises names no playlist). A ref is a Spotify id bare, every other service's
// id as `<service>:<id>` (models.token). Order of the sources: Spotify, Qobuz, SoundCloud, YouTube Music.

const SPOTIFY_URL = /^https?:\/\/open\.spotify\.com\/(?:intl-[A-Za-z-]+\/)?playlist\/([A-Za-z0-9]{22})(?:[/?#].*)?$/;
const SPOTIFY_URI = /^spotify:playlist:([A-Za-z0-9]{22})$/;
const QOBUZ_PLAYER = /^https?:\/\/(?:open|play|listen)\.qobuz\.com\/playlist\/(\d+)(?:[/?#].*)?$/i;
const QOBUZ_STORE = /^https?:\/\/www\.qobuz\.com\/[a-z]{2}-[a-z]{2}\/playlists\/[^/?#]+\/(\d+)(?:[/?#].*)?$/i;
const SC_HOST = String.raw`https?:\/\/(?:(?:www|m)\.)?soundcloud\.com`;
const SC_TAIL = String.raw`\/?(?:[?#].*)?`;
const SC_SET = new RegExp(`^${SC_HOST}/([\\w-]+)/sets/([:\\w-]+)(?:/([^?/#]+))?${SC_TAIL}$`, 'i');
const SC_LIKES = new RegExp(`^${SC_HOST}/([\\w-]+)/likes${SC_TAIL}$`, 'i');
const YT_HOSTS = ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'];
const YT_LIST_ID = /^[A-Za-z0-9_-]+$/;

function spotify(link: string): string | null {
  return (SPOTIFY_URL.exec(link) ?? SPOTIFY_URI.exec(link))?.[1] ?? null;
}

function qobuz(link: string): string | null {
  const m = QOBUZ_PLAYER.exec(link) ?? QOBUZ_STORE.exec(link);
  return m ? `qobuz:${m[1]}` : null;
}

/** The link's path lowercased, a private set's secret token keeping its case; discover is no person's. */
function soundcloud(link: string): string | null {
  const s = SC_SET.exec(link);
  if (s) {
    const user = s[1].toLowerCase();
    if (user === 'discover') return null;
    const id = `${user}/sets/${s[2].toLowerCase()}`;
    return `soundcloud:${s[3] ? `${id}/${s[3]}` : id}`;
  }
  const k = SC_LIKES.exec(link);
  return k && k[1].toLowerCase() !== 'discover' ? `soundcloud:${k[1].toLowerCase()}/likes` : null;
}

/** The `list=` id (case kept) of a playlist or watch link, or a music.youtube.com `browse/VL<id>` link. */
function youtubeMusic(link: string): string | null {
  let u: URL;
  try { u = new URL(link); } catch { return null; }
  const host = u.hostname.toLowerCase();
  if ((u.protocol !== 'http:' && u.protocol !== 'https:') || !YT_HOSTS.includes(host)) return null;
  const path = u.pathname.replace(/\/+$/, '');
  let id: string | null = null;
  if (path === '/browse' || path.startsWith('/browse/')) {
    const item = path.slice('/browse/'.length);
    if (host === 'music.youtube.com' && item.startsWith('VL') && !item.includes('/')) id = item.slice(2);
  } else if (path === '/playlist' || (path === '/watch' && u.searchParams.get('v'))) {
    id = u.searchParams.get('list');
  }
  return id && YT_LIST_ID.test(id) ? `youtube_music:${id}` : null;
}

/** sources.recognise: the ref of the playlist `link` names, or null when no source recognises it. */
export function recognise(link: string): string | null {
  const l = (link ?? '').trim();
  return spotify(l) ?? qobuz(l) ?? soundcloud(l) ?? youtubeMusic(l);
}

/** The link playlists.txt stores for a ref (each source's `canonical_link`). */
export function canonicalLink(ref: string): string {
  const [service, id] = ref.includes(':') ? [ref.slice(0, ref.indexOf(':')), ref.slice(ref.indexOf(':') + 1)] : ['spotify', ref];
  if (service === 'qobuz') return `https://open.qobuz.com/playlist/${id}`;
  if (service === 'soundcloud') return `https://soundcloud.com/${id}`;
  if (service === 'youtube_music') return `https://music.youtube.com/playlist?list=${id}`;
  return `https://open.spotify.com/playlist/${id}`;
}
