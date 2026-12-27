"""Classify original exercise inputs when validating the source study."""


def primary(tid,trials):
    if tid in trials['public']:return 'tested'
    if tid in trials.get('onsite',{}):return 'onsite'
    if tid in trials.get('editors',{}):
        return 'limited' if trials['editors'][tid]['status']=='blocked' else 'client'
    if tid in trials['samples']:return 'sample'
    if tid in trials['local']['cases']:
        return {'local-cli':'client','local-sdk':'sdk','local-contract':'contract'}[trials['local']['cases'][tid]['mode']]
    if tid in ('A01','A02','A05'):return 'client'
    if tid.startswith('R'):return 'simulation'
    return 'pending'
