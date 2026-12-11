"""Match locally installed COTW Companion fur images via its published metadata."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import paths

DATA = Path(__file__).resolve().parent / 'data'
ANIMAL_ALIASES = {
 'pintail':'northernpintail','eurorabbit':'europeanrabbit','woodcock':'eurasianwoodcock',
 'eurobison':'europeanbison','jackrabbit':'whitetailedjackrabbit',
 'collpeccary':'collaredpeccary','sstripedjackal':'sidestripedjackal','muskdeer':'siberianmuskdeer',
 'antjackrabbit':'antelopejackrabbit','rmbighornsheep':'bighornsheep','tbeangoose':'tundrabeangoose',
 'amalligator':'americanalligator','sesibex':'southeasternspanishibex','muntjac':'northernredmuntjac',
 'raccoon':'commonraccoon','hduck':'harlequinduck','pheasant':'ringneckedpheasant',
 'rmelk':'rockymountainelk','rgturkey':'riograndeturkey','cinteal':'cinnamonteal',
 'egkangaroo':'easterngraykangaroo','wmcoati':'westernmountaincoati','euteal':'eurasianteal',
 'pinemarten':'eurasianpinemarten','euwigeon':'eurasianwigeon','ewturkey':'easternwildturkey',
 'beaver':'northamericanbeaver','wcapercaillie':'westerncapercaillie','satapir':'southamericantapir',
 'greywolf':'graywolf','swcrocodile':'saltwatercrocodile','ectrabbit':'easterncottontailrabbit',
 'bobcat':'mexicanbobcat','eurobadger':'europeanbadger',
 'turkey':'merriamturkey','caribou2':'woodlandcaribou',
}
# Normalized aliases only; uncertain names intentionally remain unmatched.
FUR_ALIASES = {
 'duskygrad':'duskygradient','hybridblue':'bluehybrid','hybridgreen':'greenhybrid',
 'melanisticc':'melanisticcharcoal',
}
SPECIES_FUR_ALIASES = {
 ('fallowdeer', 'yellow'): 'chocolate',
}

def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value).casefold()) if c.isascii() and c.isalnum())

def _load(name):
    try:
        return json.loads((DATA / ('companion_' + name + '.json')).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []

@lru_cache(maxsize=1)
def _tables():
    animals = {normalize(x['NAME'].split(':')[-1]): x['ID'] for x in _load('animals')}
    furs = {normalize(x['NAME'].split(':')[-1]): x['ID'] for x in _load('furs')}
    images = {(x['ANIMAL_ID'], x['FUR_ID']): x for x in _load('animalsfursimages')}
    return animals, furs, images

def image_names(species_name, fur_name, gender, reserve=None):
    if not species_name or not fur_name or gender not in ('male', 'female'):
        return []
    animals, furs, images = _tables()
    animal_key = normalize(species_name)
    if animal_key == 'turkey' and reserve == 9:
        animal_key = 'merriamturkey'
    animal_key = normalize(ANIMAL_ALIASES.get(animal_key, animal_key))
    fur_key = normalize(fur_name)
    fur_key = SPECIES_FUR_ALIASES.get((animal_key, fur_key), FUR_ALIASES.get(fur_key, fur_key))
    animal_id, fur_id = animals.get(animal_key), furs.get(fur_key)
    if animal_id is None or fur_id is None:
        return []
    record = images.get((animal_id, fur_id))
    if not record:
        return []
    variants = record.get('IMAGES') or {}
    names = variants.get(gender.upper())
    if not names and record.get('SHARED') is True:
        names = variants.get('MALE') or variants.get('FEMALE')
    return [name + '.webp' for name in names or [] if isinstance(name, str) and re.fullmatch(r'[a-z0-9_]+', name)]

def _slug(value):
    return re.sub(r'[^a-z0-9]+', '_', str(value).casefold()).strip('_')


def matching_files(directory, filenames):
    """Look up already identified assets in both the external and bundled gallery."""
    roots = dict.fromkeys((
        Path(directory) if directory else None,
        DATA / 'species_portraits',
        paths.bundle_root() / 'fur_gallery',
    ))
    names = tuple(filenames)
    for root in roots:
        if root is None:
            continue
        hits = [root / name for name in names
                if re.fullmatch(r'[a-z0-9_]+\.webp', name) and (root / name).is_file()]
        if hits:
            return hits
    return []


def local_images(directory, species_name, fur_name, gender, reserve=None):
    images = matching_files(directory, image_names(species_name, fur_name, gender, reserve))
    if images:
        return images
    # Direct filename fallback for brand-new DLC species not yet in companion metadata
    sp_slug = _slug(species_name)
    fur_slug = _slug(fur_name)
    if sp_slug and fur_slug and gender in ('male', 'female'):
        return matching_files(directory, (f'{sp_slug}_{fur_slug}_{gender}.webp', f'{sp_slug}_{fur_slug}.webp'))
    return []


def species_references(species_name):
    """Separately labeled game references; none of these identify a specific fur."""
    root = DATA / 'species_reference'
    stem = _slug(species_name)
    references = (
        (root / f'{stem}.webp', '游戏物种参考图'),
        (root / f'{stem}_concept.webp', '官方传奇毛色概念图 · 六种总览'),
    )
    return [(path, label) for path, label in references if path.is_file()]


def sample_credit(path):
    if path and Path(path).name == "pere_davids_deer_melanistic_male.webp":
        return "雄性实机参考 · LadyLegendXO"
    return ""
