/**
 * Twistor Social string catalog (TW-652).
 *
 * Every member-facing string ships from this catalog in English and
 * Spanish at parity (TW-646 Section 3). No component hardcodes copy.
 * The two catalogs carry identical key sets; the parity test in
 * __tests__/strings.test.js fails the build if they drift.
 *
 * The consent strings below are a faithful plain-language rendering of
 * the elements Angela's TW-654 package requires on these screens
 * (Section 1.4, item 1): what is captured, the exclusive purposes, the
 * retention and destruction schedule as amended by D2, the no-sale
 * covenant, withdrawal, and band-only age handling. Final consent text
 * is subject to the outside counsel review authorized under D1, and
 * the Spanish rendering is subject to the human translation review
 * TW-646 Section 3 requires; both flags are filed on TW-652.
 *
 * Prepared by Twistor Holdings LLC
 */

// The versions recorded with every grant in vfy_consents
// (policy_version, retention_schedule_version). Bump only when Angela
// publishes a new version of the text or the schedule; the version a
// member saw is a legal record, never an implementation detail.
export const BIOMETRIC_POLICY_VERSION = '1.0'
export const RETENTION_SCHEDULE_VERSION = '1.0'

export const SUPPORTED_LOCALES = ['en', 'es']

export function getStrings(locale) {
  return STRINGS[locale] || STRINGS.en
}

/** Fill {name} placeholders in a catalog string. */
export function fill(template, vars) {
  return template.replace(/\{(\w+)\}/g, (match, key) =>
    Object.prototype.hasOwnProperty.call(vars, key) ? String(vars[key]) : match,
  )
}

export const STRINGS = {
  en: {
    common: {
      notNow: 'Not now',
      continue: 'Continue',
      stepConsent: 'Step 1 of 4: Consent',
      doorBadge: 'Checked at the door',
    },
    chip: {
      aria21: 'Age band: 21 plus',
      aria18: 'Age band: 18 to 20',
      ariaTeen: 'Teen account',
    },
    standing: {
      title: 'Your standing',
      ladderTitle: 'The ladder',
      futurePhase: 'Coming in a later phase',
      verifiedFutureBody:
        'Door verification is part of the design for Twistor Social, planned for a later phase. It is not live yet, and it is not a tier you can earn today.',
      regularMeaning: 'You come around. People have seen your face more than once.',
      fixtureMeaning: 'The room expects you. Your series counts on you.',
      pillarMeaning: 'You hold rooms up. You host, and people come back.',
      keyholderMeaning: 'Your name opens doors, including for other people.',
      tierNameVerified: 'Verified',
      tierNameRegular: 'Regular',
      tierNameFixture: 'Fixture',
      tierNamePillar: 'Pillar',
      tierNameKeyholder: 'Keyholder',
      stateEarned: 'Earned',
      stateCurrent: 'Current',
      stateNext: 'Next',
      stateUpcoming: 'Not yet',
      noTierYet: 'No standing tier yet',
      noTierBody: 'Your first tier is Regular. You earn it by showing up.',
      showsUp: 'Shows up: {percent} percent',
      buildingRecord: 'New: still building a record',
      nextTitle: 'Next: {tier}',
      topTier: 'Keyholder is the top of the ladder. There is no rung above it.',
      teenCapNote: 'For teen accounts, Pillar is the top of the ladder.',
      detailTitle: 'Your record',
      condNights: 'Nights out',
      condShowRate: 'Show rate',
      condCorroboration: 'A series streak or vouches',
      condStreak: 'Series streak',
      condVouches: 'Vouches from members you shared a room with',
      condWmaRate: 'Would meet again rate',
      condWmaReviews: 'Reviews from people you met',
      condHostedClean: 'Hosted rooms that ran clean',
      condTenureDays: 'Days as a member',
      condOr: 'or',
      condFact: '{current} of {target}',
      condFactRate: '{current} percent of {target} percent',
      condNoRate: 'No RSVPs yet',
      condRemaining: '{remaining} to go',
      condMet: 'Done',
      detailNights: '{count} completed nights out',
      detailShowRate: 'Shows up: {percent} percent ({completed} of {decided} RSVPs)',
      detailWma: 'Would meet again: {percent} percent across {count} reviews',
      detailWmaNone: 'No reviews yet',
      detailHosted: '{count} hosted rooms that ran clean',
      detailStreak: 'Best series streak: {count} in a row',
      detailVouches: '{count} vouches from members you shared a room with',
      detailTenure: '{count} days as a member',
      movementDormancy: 'Your standing last moved because you went quiet.',
      movementConduct: 'Your standing last moved because of conduct.',
      suspendedTitle: 'Your standing is paused',
      suspendedBody:
        'While your safety band is {band}, your tier is not shown and its rewards stay off. Your record below is still yours to see. Standing returns when the band recovers through conduct and time.',
      bandWatch: 'watch',
      bandRestricted: 'restricted',
      loading: 'Loading your standing',
      errorTitle: 'We could not load your standing',
      errorBody: 'Your record is safe. Try again in a moment.',
      retry: 'Try again',
    },
    explain: {
      title: 'The door check, before your first night out',
      lede: 'Everyone on Twistor Social passes the same ID check, the way a good door checks everyone in line. It happens once, here, before the night starts.',
      whatTitle: 'What we capture',
      documentLabel: 'Your ID',
      document:
        'A photo of your government ID, front and back, or the photo page of your passport.',
      selfieLabel: 'A live selfie',
      selfie:
        'A short live camera check, so we can match your face to the ID.',
      templateLabel: 'A face template',
      template:
        'From the two, we build a face template: a mathematical map of your face. The template is the thing we keep.',
      whyTitle: 'Why we capture it',
      purposeVerify:
        'To confirm you are who you say you are, and which age band is yours. We record the band, never your birthdate.',
      purposeDuplicates:
        'To keep one person to one verified account, so nobody can return under a fresh signup after a ban.',
      purposeIntegrity:
        'To keep the room honest after the check, so the person who shows up is the person who verified.',
    },
    schedule: {
      title: 'What we keep, and when it is destroyed',
      photosLabel: 'Your ID and selfie photos',
      photos:
        'Destroyed when your check is decided, and never kept longer than 72 hours.',
      templateLabel: 'Your face template',
      template:
        'Kept only while your account stays verified. It stays inside the verification service, encrypted. Nothing outside that service ever receives it: the rest of Twistor Social only ever learns yes or no.',
      closureLabel: 'If you close your account',
      closure: 'Your template is destroyed with the account.',
      dormancyLabel: 'If you stop using Twistor Social',
      dormancy:
        'Your template is destroyed 24 months after your last activity. We notify you before it happens, your account returns to unverified, and you can verify again whenever you like.',
      withdrawLabel: 'If you withdraw consent',
      withdraw:
        'You can withdraw in Settings at any time. Your template is destroyed and your account returns to browsing only, the same as before you verified.',
      noSaleLabel: 'Never sold',
      noSale:
        'We never sell, lease, or trade your template or your photos. That promise stands in our published biometric policy, not just on this screen.',
      policyLink: 'Read the full biometric policy',
    },
    grant: {
      title: 'This consent stands on its own',
      body: 'It is separate from the Terms of Service. Agreeing to the terms does not give this consent, and this consent does not accept the terms.',
      summary:
        'You consent to the capture on the two screens before this one: an ID photo, a live selfie, and the face template built from them, kept and destroyed on the schedule you just read.',
      attest:
        'I understand what will be captured, why, how long it is kept, and when it is destroyed. I agree to the creation and keeping of my face template on that schedule.',
      agree: 'I agree. Start the check',
      versionLine:
        'Biometric consent, policy version {policyVersion}. Retention schedule version {retentionVersion}. The version you saw is recorded with your consent.',
    },
    declined: {
      title: 'No problem at all',
      body: 'Nothing was captured. No photo, no template, nothing to delete.',
      body2:
        'You can keep browsing public events and groups. The check stays here if you change your mind, and we will not keep asking.',
      browse: 'Back to browsing',
    },
    capture: {
      title: 'Now the check itself',
      body: 'Your camera opens next: first your ID, then the live selfie. Retakes are free and unpenalized, as many as you need.',
      guidance:
        'Good light helps the most. If the camera check cannot read you, that is a limit of the camera, never a verdict on you.',
      start: 'Open the camera check',
      assistedNote:
        'If the live challenge is not possible for you, a trained reviewer can run the check with assisted capture instead.',
      assisted: 'Use human review instead',
    },
    pending: {
      title: 'A person is taking a look',
      body: 'Your check was routed to a trained reviewer. That is a normal part of this process, and it happens for every kind of reason, most of them about lighting and camera quality.',
      body2:
        'We notify you the moment there is a decision. Until then, you can keep browsing public events and groups.',
      browse: 'Keep browsing',
    },
    approved: {
      title21: 'You are verified 21+',
      title18: 'You are verified 18+',
      titleTeen: 'You are verified',
      body: 'The room sees your band, never your birthdate. Your ID and selfie photos are destroyed on the schedule you agreed to; your template stays in the verification service, on that same schedule.',
      start: 'Start exploring',
    },
    rejected: {
      title: 'We could not verify you this time',
      body: 'That is a limit of the check, not a verdict on you, and it is never the last word.',
      retakeLabel: 'Try again with guidance',
      retake:
        'Retake the camera check. The guidance walks you through light, distance, and glare, and retakes are always free.',
      retakeAction: 'Retake the check',
      reviewLabel: 'Ask for a human review',
      review: 'A trained reviewer takes a fresh look at your check.',
      reviewAction: 'Request human review',
    },
    dormant: {
      title: 'Your verification has lapsed',
      dateLine: 'Your face template was destroyed on {date}, on the published schedule.',
      body: 'It had been 24 months since your last activity here. Your account is unverified again, which means browsing works and posting waits, the same as before you first verified.',
      body2:
        'Nothing else changed. Your profile, your groups, and your history are still yours.',
      reverify: 'Verify again',
    },
    feed: {
      title: 'Your feed',
      loading: 'Loading your feed...',
      errorTitle: 'Your feed did not load',
      errorBody:
        'Something went wrong on our side. Your posts and groups are unchanged.',
      retry: 'Try again',
      emptyTitle: 'Nothing here yet',
      emptyBody:
        'When members post in your metro and your groups, their posts land here. Post the first one.',
      composerPlaceholder: 'Share what you are up to...',
      composerPost: 'Post',
      composerPosting: 'Posting...',
      composerMetro: 'Post to your metro',
      composerGroup: 'Post to {name}',
      composerPhoto: 'Add a photo',
      composerPhotoNote:
        'Photo uploads are not live yet. Text posts work today; photos arrive with the media service.',
      composerTooLong: 'Posts can be up to 4,000 characters.',
      formatQuick: 'Quick',
      formatUpdate: 'Update',
      formatVideo: 'Video',
      composerQuickPlaceholder: 'Say it fast...',
      composerVideoPlaceholder: 'Tell the story of your clip...',
      charCount: '{count}/{max}',
      quickTooLong: 'Quick posts can be up to 280 characters.',
      composerVideo: 'Add a video',
      composerVideoNote:
        'Video uploads are not live yet. You can write the caption now; the clip attaches when the media service opens.',
      videoAttached: 'Video attached: {name}',
      attachFailed: 'That file did not attach.',
      repost: 'Repost',
      repostedBy: '{name} reposted',
      repostedByYou: 'You reposted',
      repostNotLive:
        'Reposts are not live yet. They land with the follow graph, and this post will be ready to spread then.',
      repostDone: 'Reposted to your followers',
      follow: 'Follow',
      following: 'Following',
      followNotLive: 'Following members is not live yet.',
      membersTitle: 'People in your metro',
      membersNotLive: 'The local member directory is not live yet.',
      membersError: 'The local member list did not load. Try again in a bit.',
      membersEmpty: 'No other members in your metro yet.',
      photoAttached: 'Photo attached: {name}',
      memberFollowers: '{count} followers',
      videoTab: 'Video',
      feedTab: 'Feed',
      videoTitle: 'Local video',
      videoScope: 'From your metro and the people you follow',
      videoEmpty: 'No local video yet. The first clip from your metro lands here.',
      backToFeed: 'Back to feed',
      scopeLocal: 'Hyper-local · your metro',
      originalPost: 'Original post',
      authorMember: 'A member',
      authorYou: 'You',
      celebrationPost: 'Celebration',
      recapPost: 'Night recap',
      profilePicUpdated: '{name} updated their profile picture',
      avatarAdd: 'Add a profile picture',
      avatarChange: 'Change profile picture',
      avatarSave: 'Save picture',
      avatarCancel: 'Cancel',
      avatarSaving: 'Saving your picture...',
      avatarSaved: 'Profile picture updated. It is posted to your feed.',
      avatarUnchanged: 'That is already your profile picture.',
      avatarRemove: 'Remove picture',
      avatarRemoved: 'Profile picture removed.',
      avatarNotLive: 'Profile pictures are not live yet.',
      avatarError: 'That picture could not be saved. Try again.',
      avatarPreviewLabel: 'How your picture will look',
      metroTag: 'Metro',
      like: 'Like',
      congrats: 'Congrats',
      celebrate: 'Celebrate',
      comment: 'Comment',
      comments: 'Comments',
      share: 'Share',
      shared: 'Link copied',
      shareFailed: 'Sharing did not work on this device.',
      commentPlaceholder: 'Add a comment...',
      commentPost: 'Reply',
      commentHeld: 'This comment is being reviewed.',
      commentsLoading: 'Loading comments...',
      commentsError: 'Comments did not load.',
      noComments: 'No comments yet. Start the conversation.',
      groupsTitle: 'Your groups',
      groupsDiscover: 'Find a group',
      groupsEmpty: 'No groups yet. Groups you join will live here.',
      join: 'Join',
      joined: 'Joined',
      requested: 'Requested',
      memberCount: '{count} members',
      nightsEmpty: 'No listed nights out right now. Check back soon.',
      notifications: 'Notifications',
      notificationsClose: 'Close notifications',
      notificationsEmpty: 'Nothing new. Likes, comments, and group news will land here.',
      notificationsNotLiveTitle: 'Notifications are on the way',
      notificationsNotLiveBody:
        'The notifications inbox is not live yet. Your likes, comments, and group activity are still recorded; they will show here when the inbox opens.',
      markAllRead: 'Mark all read',
      notificationsError: 'Notifications did not load. Try again in a bit.',
      actionFailed: 'That did not go through. Try again.',
      commentTooLong: 'Comments can be up to 2,000 characters.',
      commentPostError: 'Your comment did not post. Try again.',
      justNow: 'just now',
      minutesAgo: '{count}m ago',
      hoursAgo: '{count}h ago',
      daysAgo: '{count}d ago',
      shellSearchPlaceholder: 'Search members...',
      shellSearchNote:
        'Member search is not live yet. Find people in People in your metro.',
      shellSearchLabel: 'Search Social',
      shellNavNights: 'Nights',
      shellNavSafety: 'Safety',
      shellShortcuts: 'Shortcuts',
      shellYourNights: 'Your nights',
      shellMetroLine: '{metro} metro',
      shellFollowingCount: '{count} following',
      shellMenuLabel: 'Your account',
      tonightTitle: 'Tonight in your metro',
      tonightEmpty: 'Nothing listed for tonight yet. When a night is forming near you, it lands here.',
      happeningTitle: 'Happening near you',
      happeningEmpty: 'No upcoming listings right now. Check back soon.',
      safetyCardTitle: 'Your safety net',
      safetyCardBody:
        'The safety net is built for your night out: when you check in, your trusted contacts hear from Social, and a missed check-in raises a welfare check to your circle.',
      safetyCardHow: 'How it works',
      safetyCardHowBody:
        'Before a night out, add the people you trust. During the night, check in from your group or event. If a check-in is missed, Social sends a welfare alert to your contacts. Contact management opens with the Safety Desk.',
    },
  },

  es: {
    common: {
      notNow: 'Ahora no',
      continue: 'Continuar',
      stepConsent: 'Paso 1 de 4: Consentimiento',
      doorBadge: 'Verificado en la puerta',
    },
    chip: {
      aria21: 'Banda de edad: 21 o más',
      aria18: 'Banda de edad: de 18 a 20',
      ariaTeen: 'Cuenta de adolescente',
    },
    standing: {
      title: 'Tu posición',
      ladderTitle: 'La escalera',
      futurePhase: 'Llega en una fase posterior',
      verifiedFutureBody:
        'La verificación en la puerta es parte del diseño de Twistor Social, prevista para una fase posterior. Todavía no está activa y no es un nivel que puedas ganar hoy.',
      regularMeaning: 'Vienes seguido. La gente ya te ha visto más de una vez.',
      fixtureMeaning: 'El lugar te espera. Tu serie cuenta contigo.',
      pillarMeaning: 'Sostienes los lugares. Organizas y la gente vuelve.',
      keyholderMeaning: 'Tu nombre abre puertas, también para otras personas.',
      tierNameVerified: 'Verificado',
      tierNameRegular: 'Habitual',
      tierNameFixture: 'De la casa',
      tierNamePillar: 'Pilar',
      tierNameKeyholder: 'Llave maestra',
      stateEarned: 'Ganado',
      stateCurrent: 'Actual',
      stateNext: 'Siguiente',
      stateUpcoming: 'Todavía no',
      noTierYet: 'Todavía no tienes nivel de posición',
      noTierBody: 'Tu primer nivel es Habitual. Lo ganas presentándote.',
      showsUp: 'Se presenta: {percent} por ciento',
      buildingRecord: 'Nuevo: todavía estás creando tu historial',
      nextTitle: 'Siguiente: {tier}',
      topTier: 'Llave maestra es lo más alto de la escalera. No hay ningún nivel por encima.',
      teenCapNote: 'Para las cuentas de adolescentes, Pilar es lo más alto de la escalera.',
      detailTitle: 'Tu historial',
      condNights: 'Noches completadas',
      condShowRate: 'Tasa de asistencia',
      condCorroboration: 'Una racha de serie o avales',
      condStreak: 'Racha de serie',
      condVouches: 'Avales de miembros con quienes compartiste un lugar',
      condWmaRate: 'Tasa de volvería a verte',
      condWmaReviews: 'Reseñas de personas que conociste',
      condHostedClean: 'Eventos organizados que salieron bien',
      condTenureDays: 'Días como miembro',
      condOr: 'o',
      condFact: '{current} de {target}',
      condFactRate: '{current} por ciento de {target} por ciento',
      condNoRate: 'Todavía no hay confirmaciones de asistencia',
      condRemaining: 'Faltan {remaining}',
      condMet: 'Cumplido',
      detailNights: '{count} noches completadas',
      detailShowRate: 'Se presenta: {percent} por ciento ({completed} de {decided} confirmaciones)',
      detailWma: 'Volvería a verte: {percent} por ciento en {count} reseñas',
      detailWmaNone: 'Todavía no hay reseñas',
      detailHosted: '{count} eventos organizados que salieron bien',
      detailStreak: 'Mejor racha de serie: {count} seguidas',
      detailVouches: '{count} avales de miembros con quienes compartiste un lugar',
      detailTenure: '{count} días como miembro',
      movementDormancy: 'Tu posición se movió por última vez porque dejaste de venir.',
      movementConduct: 'Tu posición se movió por última vez por conducta.',
      suspendedTitle: 'Tu posición está en pausa',
      suspendedBody:
        'Mientras tu banda de seguridad sea {band}, tu nivel no se muestra y sus beneficios quedan desactivados. Tu historial, abajo, sigue siendo tuyo. La posición vuelve cuando la banda se recupera con conducta y tiempo.',
      bandWatch: 'observación',
      bandRestricted: 'restringida',
      loading: 'Cargando tu posición',
      errorTitle: 'No pudimos cargar tu posición',
      errorBody: 'Tu historial está a salvo. Inténtalo de nuevo en un momento.',
      retry: 'Intentar de nuevo',
    },
    explain: {
      title: 'El control de la puerta, antes de tu primera noche',
      lede: 'Toda persona en Twistor Social pasa el mismo control de identificación, como una buena puerta que revisa a toda la fila. Se hace una sola vez, aquí, antes de que empiece la noche.',
      whatTitle: 'Qué capturamos',
      documentLabel: 'Tu identificación',
      document:
        'Una foto de tu identificación oficial, frente y reverso, o la página con foto de tu pasaporte.',
      selfieLabel: 'Una selfie en vivo',
      selfie:
        'Una breve revisión con la cámara en vivo, para comparar tu rostro con la identificación.',
      templateLabel: 'Una plantilla facial',
      template:
        'Con ambas creamos una plantilla facial: un mapa matemático de tu rostro. La plantilla es lo que conservamos.',
      whyTitle: 'Para qué lo capturamos',
      purposeVerify:
        'Para confirmar que eres quien dices ser y cuál es tu banda de edad. Registramos la banda, nunca tu fecha de nacimiento.',
      purposeDuplicates:
        'Para mantener una sola cuenta verificada por persona, de modo que nadie pueda volver con un registro nuevo después de una expulsión.',
      purposeIntegrity:
        'Para mantener la honestidad del lugar después del control, de modo que quien se presenta sea la persona que se verificó.',
    },
    schedule: {
      title: 'Qué conservamos y cuándo se destruye',
      photosLabel: 'Las fotos de tu identificación y tu selfie',
      photos:
        'Se destruyen cuando se decide tu verificación y nunca se conservan más de 72 horas.',
      templateLabel: 'Tu plantilla facial',
      template:
        'Se conserva solo mientras tu cuenta siga verificada. Permanece dentro del servicio de verificación, cifrada. Nada fuera de ese servicio la recibe jamás: el resto de Twistor Social solo conoce un sí o un no.',
      closureLabel: 'Si cierras tu cuenta',
      closure: 'Tu plantilla se destruye con la cuenta.',
      dormancyLabel: 'Si dejas de usar Twistor Social',
      dormancy:
        'Tu plantilla se destruye 24 meses después de tu última actividad. Te avisamos antes de que ocurra, tu cuenta vuelve a estar sin verificar y puedes verificarte de nuevo cuando quieras.',
      withdrawLabel: 'Si retiras tu consentimiento',
      withdraw:
        'Puedes retirarlo en Ajustes en cualquier momento. Tu plantilla se destruye y tu cuenta vuelve a ser solo de lectura, igual que antes de verificarte.',
      noSaleLabel: 'Nunca se vende',
      noSale:
        'Nunca vendemos, arrendamos ni intercambiamos tu plantilla ni tus fotos. Esa promesa consta en nuestra política biométrica publicada, no solo en esta pantalla.',
      policyLink: 'Leer la política biométrica completa',
    },
    grant: {
      title: 'Este consentimiento vale por sí solo',
      body: 'Es independiente de los Términos de Servicio. Aceptar los términos no otorga este consentimiento, y este consentimiento no acepta los términos.',
      summary:
        'Aceptas la captura descrita en las dos pantallas anteriores: una foto de tu identificación, una selfie en vivo y la plantilla facial creada a partir de ellas, conservada y destruida según el calendario que acabas de leer.',
      attest:
        'Entiendo qué se capturará, para qué, cuánto tiempo se conservará y cuándo se destruirá. Acepto la creación y conservación de mi plantilla facial según ese calendario.',
      agree: 'Acepto. Empezar la verificación',
      versionLine:
        'Consentimiento biométrico, versión de política {policyVersion}. Versión del calendario de retención {retentionVersion}. La versión que viste queda registrada con tu consentimiento.',
    },
    declined: {
      title: 'Sin ningún problema',
      body: 'No se capturó nada. Ni foto, ni plantilla, nada que borrar.',
      body2:
        'Puedes seguir explorando los eventos y grupos públicos. La verificación seguirá aquí si cambias de opinión, y no te lo estaremos preguntando.',
      browse: 'Volver a explorar',
    },
    capture: {
      title: 'Ahora sí, la verificación',
      body: 'A continuación se abre tu cámara: primero tu identificación, después la selfie en vivo. Puedes repetir las tomas gratis y sin penalización, las veces que necesites.',
      guidance:
        'Buena luz es lo que más ayuda. Si la cámara no logra leerte, eso es un límite de la cámara, nunca un juicio sobre ti.',
      start: 'Abrir la verificación con cámara',
      assistedNote:
        'Si el desafío en vivo no es posible para ti, una persona capacitada puede hacer la verificación con captura asistida.',
      assisted: 'Usar revisión humana',
    },
    pending: {
      title: 'Una persona está revisando tu caso',
      body: 'Tu verificación pasó a una persona capacitada. Es una parte normal de este proceso y ocurre por todo tipo de razones, la mayoría relacionadas con la luz y la calidad de la cámara.',
      body2:
        'Te avisaremos en cuanto haya una decisión. Mientras tanto, puedes seguir explorando los eventos y grupos públicos.',
      browse: 'Seguir explorando',
    },
    approved: {
      title21: 'Verificación completa: 21+',
      title18: 'Verificación completa: 18+',
      titleTeen: 'Verificación completa',
      body: 'El lugar ve tu banda, nunca tu fecha de nacimiento. Las fotos de tu identificación y tu selfie se destruyen según el calendario que aceptaste; tu plantilla permanece en el servicio de verificación, con ese mismo calendario.',
      start: 'Empezar a explorar',
    },
    rejected: {
      title: 'Esta vez no pudimos verificarte',
      body: 'Eso es un límite de la verificación, no un juicio sobre ti, y nunca es la última palabra.',
      retakeLabel: 'Intentarlo de nuevo con guía',
      retake:
        'Repite la verificación con cámara. La guía te acompaña con la luz, la distancia y los reflejos, y repetir es siempre gratis.',
      retakeAction: 'Repetir la verificación',
      reviewLabel: 'Pedir una revisión humana',
      review: 'Una persona capacitada revisa tu verificación con ojos nuevos.',
      reviewAction: 'Solicitar revisión humana',
    },
    dormant: {
      title: 'Tu verificación venció',
      dateLine: 'Tu plantilla facial se destruyó el {date}, según el calendario publicado.',
      body: 'Habían pasado 24 meses desde tu última actividad aquí. Tu cuenta volvió a estar sin verificar: explorar funciona y publicar espera, igual que antes de tu primera verificación.',
      body2:
        'Nada más cambió. Tu perfil, tus grupos y tu historial siguen siendo tuyos.',
      reverify: 'Verificarme de nuevo',
    },
    feed: {
      title: 'Tu feed',
      loading: 'Cargando tu feed...',
      errorTitle: 'Tu feed no cargó',
      errorBody:
        'Algo salió mal de nuestro lado. Tus publicaciones y grupos no cambiaron.',
      retry: 'Intentar de nuevo',
      emptyTitle: 'Nada por aquí todavía',
      emptyBody:
        'Cuando los miembros publiquen en tu metro y tus grupos, sus publicaciones llegarán aquí. Publica la primera.',
      composerPlaceholder: 'Comparte qué estás haciendo...',
      composerPost: 'Publicar',
      composerPosting: 'Publicando...',
      composerMetro: 'Publicar en tu metro',
      composerGroup: 'Publicar en {name}',
      composerPhoto: 'Agregar una foto',
      composerPhotoNote:
        'La subida de fotos aún no está activa. Las publicaciones de texto funcionan hoy; las fotos llegan con el servicio de medios.',
      composerTooLong: 'Las publicaciones pueden tener hasta 4.000 caracteres.',
      formatQuick: 'Rápido',
      formatUpdate: 'Novedad',
      formatVideo: 'Video',
      composerQuickPlaceholder: 'Dilo rápido...',
      composerVideoPlaceholder: 'Cuenta la historia de tu clip...',
      charCount: '{count}/{max}',
      quickTooLong: 'Las publicaciones rápidas pueden tener hasta 280 caracteres.',
      composerVideo: 'Agregar un video',
      composerVideoNote:
        'La subida de videos aún no está activa. Puedes escribir el texto ahora; el clip se adjuntará cuando abra el servicio de medios.',
      videoAttached: 'Video adjunto: {name}',
      attachFailed: 'Ese archivo no se adjuntó.',
      repost: 'Republicar',
      repostedBy: '{name} republicó',
      repostedByYou: 'Republicaste esto',
      repostNotLive:
        'Republicar aún no está activo. Llega con el grafo de seguidores, y esta publicación estará lista para difundirse entonces.',
      repostDone: 'Republicado para tus seguidores',
      follow: 'Seguir',
      following: 'Siguiendo',
      followNotLive: 'Seguir miembros aún no está activo.',
      membersTitle: 'Gente de tu metro',
      membersNotLive: 'El directorio local de miembros aún no está activo.',
      membersError: 'La lista local de miembros no cargó. Inténtalo de nuevo en un momento.',
      membersEmpty: 'Todavía no hay otros miembros en tu metro.',
      photoAttached: 'Foto adjunta: {name}',
      memberFollowers: '{count} seguidores',
      videoTab: 'Video',
      feedTab: 'Feed',
      videoTitle: 'Video local',
      videoScope: 'De tu metro y de la gente que sigues',
      videoEmpty: 'Todavía no hay video local. El primer clip de tu metro llegará aquí.',
      backToFeed: 'Volver al feed',
      scopeLocal: 'Hiperlocal · tu metro',
      originalPost: 'Publicación original',
      profilePicUpdated: '{name} actualizó su foto de perfil',
      avatarAdd: 'Añade una foto de perfil',
      avatarChange: 'Cambiar foto de perfil',
      avatarSave: 'Guardar foto',
      avatarCancel: 'Cancelar',
      avatarSaving: 'Guardando tu foto...',
      avatarSaved: 'Foto de perfil actualizada. Se publicó en tu feed.',
      avatarUnchanged: 'Esa ya es tu foto de perfil.',
      avatarRemove: 'Quitar foto',
      avatarRemoved: 'Foto de perfil eliminada.',
      avatarNotLive: 'Las fotos de perfil aún no están activas.',
      avatarError: 'Esa foto no se pudo guardar. Inténtalo de nuevo.',
      avatarPreviewLabel: 'Así se verá tu foto',
      authorMember: 'Un miembro',
      authorYou: 'Tú',
      celebrationPost: 'Celebración',
      recapPost: 'Resumen de la noche',
      metroTag: 'Metro',
      like: 'Me gusta',
      congrats: 'Felicidades',
      celebrate: 'Celebrar',
      comment: 'Comentar',
      comments: 'Comentarios',
      share: 'Compartir',
      shared: 'Enlace copiado',
      shareFailed: 'Compartir no funcionó en este dispositivo.',
      commentPlaceholder: 'Agrega un comentario...',
      commentPost: 'Responder',
      commentHeld: 'Este comentario está en revisión.',
      commentsLoading: 'Cargando comentarios...',
      commentsError: 'Los comentarios no cargaron.',
      noComments: 'Sin comentarios todavía. Inicia la conversación.',
      groupsTitle: 'Tus grupos',
      groupsDiscover: 'Encuentra un grupo',
      groupsEmpty: 'Sin grupos todavía. Los grupos a los que te unas vivirán aquí.',
      join: 'Unirme',
      joined: 'Miembro',
      requested: 'Solicitado',
      memberCount: '{count} miembros',
      nightsEmpty: 'No hay salidas listadas ahora. Vuelve pronto.',
      notifications: 'Notificaciones',
      notificationsClose: 'Cerrar notificaciones',
      notificationsEmpty: 'Nada nuevo. Los me gusta, comentarios y novedades de grupos llegarán aquí.',
      notificationsNotLiveTitle: 'Las notificaciones están en camino',
      notificationsNotLiveBody:
        'La bandeja de notificaciones aún no está activa. Tus me gusta, comentarios y actividad de grupos se siguen registrando; aparecerán aquí cuando la bandeja abra.',
      markAllRead: 'Marcar todo como leído',
      notificationsError: 'Las notificaciones no cargaron. Inténtalo de nuevo en un momento.',
      actionFailed: 'Eso no se envió. Inténtalo de nuevo.',
      commentTooLong: 'Los comentarios pueden tener hasta 2.000 caracteres.',
      commentPostError: 'Tu comentario no se publicó. Inténtalo de nuevo.',
      justNow: 'ahora mismo',
      minutesAgo: 'hace {count}m',
      hoursAgo: 'hace {count}h',
      daysAgo: 'hace {count}d',
      shellSearchPlaceholder: 'Busca miembros...',
      shellSearchNote:
        'La búsqueda de miembros aún no está activa. Encuentra personas en Personas en tu metro.',
      shellSearchLabel: 'Buscar en Social',
      shellNavNights: 'Salidas',
      shellNavSafety: 'Seguridad',
      shellShortcuts: 'Accesos',
      shellYourNights: 'Tus salidas',
      shellMetroLine: 'Metro de {metro}',
      shellFollowingCount: 'Siguiendo a {count}',
      shellMenuLabel: 'Tu cuenta',
      tonightTitle: 'Esta noche en tu metro',
      tonightEmpty: 'Nada listado para esta noche todavía. Cuando una salida se forme cerca de ti, llegará aquí.',
      happeningTitle: 'Pasando cerca de ti',
      happeningEmpty: 'No hay listados próximos ahora. Vuelve pronto.',
      safetyCardTitle: 'Tu red de seguridad',
      safetyCardBody:
        'La red de seguridad está hecha para tu salida: cuando te registras, tus contactos de confianza reciben noticias de Social, y un registro perdido activa una verificación de bienestar a tu círculo.',
      safetyCardHow: 'Cómo funciona',
      safetyCardHowBody:
        'Antes de salir, agrega a las personas en quienes confías. Durante la noche, regístrate desde tu grupo o evento. Si un registro se pierde, Social envía una alerta de bienestar a tus contactos. La gestión de contactos abre con el Centro de Seguridad.',
    },
  },
}
