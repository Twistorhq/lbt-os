import { useSocialTheme } from '../../lib/socialTheme'
import './social.css'

/**
 * SocScreen (TW-652, pattern 00).
 *
 * The member-surface shell: day scheme by default, 16px thumb padding,
 * content capped at 560px, screen-reader order following thumb order
 * (step, title, content, then the fixed action bar rendered by the
 * caller after this element). The venue scheme is context-switched by
 * the surfaces that live in dark rooms; the consent flow never uses it
 * (pattern 01).
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocScreen({
  step,
  title,
  children,
  scheme = 'day',
  wide = false,
  themed = false,
}) {
  // TW-1828: member surfaces opt in to the member's light / dark
  // theme. The consent flow does not (pattern 01: a day surface by
  // decision), and the venue scheme stays dark in both themes.
  const [theme] = useSocialTheme()
  return (
    <main
      className={wide ? 'soc-screen soc-screen--wide' : 'soc-screen'}
      data-social-scheme={scheme}
      data-social-theme={themed ? theme : 'light'}
    >
      <div className={wide ? 'soc-screen__inner soc-screen__inner--wide' : 'soc-screen__inner'}>
        {step ? <p className="soc-step">{step}</p> : null}
        {title ? <h1 className="soc-title">{title}</h1> : null}
        {children}
      </div>
    </main>
  )
}
