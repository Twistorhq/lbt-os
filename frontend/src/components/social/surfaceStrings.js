/**
 * Copy for the surface pager and the home (founder redesign, Dec 13
 * 2026). Kept beside strings.js, not inside it, so open PRs editing
 * the main catalog (#16 check-in copy) and this one never touch the
 * same lines. No em-dash characters (CLAUDE.md rule 9).
 *
 * Prepared by Twistor Holdings LLC
 */

export const SURFACE_STRINGS = {
  en: {
    pagerLabel: 'Twistor Social surfaces',
    reels: 'Reels',
    quick: 'Quick',
    posts: 'Posts',
    nights: 'Nights',
    all: 'Everything',
    reelsHint: 'Local video, newest first',
    quickHint: 'Quick text and quick replies',
    postsHint: 'Updates and pictures',
    nightsHint: 'Tonight and nights with your people',
    localChip: 'Local · {metro}',
    localChipUnknown: 'Local · your metro',
    swipeHint: 'Swipe left or right for Quick, Posts and Nights',
    loadingFeed: 'Loading your feed',
    posting: 'Posting...',
    postPending: 'Sending to your metro',
    updated: 'New activity. Showing the latest.',
  },
  es: {
    pagerLabel: 'Secciones de Twistor Social',
    reels: 'Reels',
    quick: 'Rápido',
    posts: 'Publicaciones',
    nights: 'Noches',
    all: 'Todo',
    reelsHint: 'Video local, lo más nuevo primero',
    quickHint: 'Texto rápido y respuestas rápidas',
    postsHint: 'Novedades y fotos',
    nightsHint: 'Esta noche y noches con tu gente',
    localChip: 'Local · {metro}',
    localChipUnknown: 'Local · tu metro',
    swipeHint: 'Desliza a la izquierda o derecha para Rápido, Publicaciones y Noches',
    loadingFeed: 'Cargando tu feed',
    posting: 'Publicando...',
    postPending: 'Enviando a tu metro',
    updated: 'Hay actividad nueva. Mostrando lo más reciente.',
  },
}

export function getSurfaceStrings(locale) {
  return SURFACE_STRINGS[locale] || SURFACE_STRINGS.en
}

export function metroLabel(homeMetro) {
  if (!homeMetro || typeof homeMetro !== 'string') return null
  return homeMetro.charAt(0).toUpperCase() + homeMetro.slice(1)
}
