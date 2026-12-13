"""Stage 1 access policy for fictional camera inventory; no external communication."""
TIERS = {
 'TIER_1_PUBLIC': ('SIMULATED_AVAILABLE', 'Demo feed only; public ownership does not imply lawful access.'),
 'TIER_2_COMMERCIAL': ('APPROVAL_REQUIRED', 'Coordinator approval and venue consent required; no live contact.'),
 'TIER_3_PRIVATE': ('RESTRICTED', 'Authorized law enforcement route only; no direct access.')
}
def policy(tier):
    status, explanation = TIERS[tier]
    return {'stream_status': status, 'access_policy': explanation}
