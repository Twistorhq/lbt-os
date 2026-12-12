"""Denver home-services compliance router (TW-1851, TW-1850 play 1).

Encoded from Angela's verified Denver rule table, Dec 11, 2026.
Classify by permit trigger and trade, never price. Three outputs:
handyman lane, licensed lane naming the exact credential, blocked.
Ambiguity defaults licensed or blocked, never handyman. Electrical
has no handyman exemption. Verification recurs monthly with
immediate suspension on lapse or supervisor departure.

Structural boundary, not a config flag: no bid, quote, contract,
supervise, guarantee, permit-pulling, or money-holding function
exists in this package, and no checkout. Lead/SaaS fee shape only.

Prepared by Twistor Holdings LLC
"""

from . import models, rules, service

__all__ = ["models", "rules", "service"]
