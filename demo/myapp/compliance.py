"""
Asks a country's official register about a truck.

Only the registration number is sent, and only when someone presses the button. The answer is
shown beside what the company typed. It never changes the truck by itself.

To add a country: write a function like netherlands() below, then add it to REGISTERS.
"""
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

TIMEOUT = 10  # seconds


class RegisterUnavailable(Exception):
    """The register gave no usable answer. This says nothing about the truck."""


@dataclass
class Record:
    """What a register says. None means it doesn't say."""
    truck: str = ''
    inspection_expiry: date | None = None
    tachograph_expiry: date | None = None
    insured: bool | None = None
    exported: bool | None = None


def ask(url, **query):
    try:
        with urlopen(f'{url}?{urlencode(query)}', timeout=TIMEOUT) as response:
            return json.load(response)
    except HTTPError as error:
        reason = 'is busy' if error.code == 429 else 'could not answer'
        raise RegisterUnavailable(f'The register {reason}. Please try again later.') from error
    except (OSError, ValueError) as error:  # no connection, too slow, or not JSON
        raise RegisterUnavailable('We could not reach the register. Please try again later.') from error


def netherlands(number):
    """RDW open data: free, no key. https://opendata.rdw.nl (dataset m9d7-ebf2)"""
    def day(text):
        return datetime.strptime(text, '%Y%m%d').date() if text else None

    def yes_or_no(text):
        return {'Ja': True, 'Nee': False}.get(text)

    found = ask('https://opendata.rdw.nl/resource/m9d7-ebf2.json', kenteken=number)
    try:
        if not found:
            return None
        truck = found[0]
        return Record(
            truck=f"{truck.get('merk', '')} {truck.get('handelsbenaming', '')}".strip()[:100],
            inspection_expiry=day(truck.get('vervaldatum_apk')),
            tachograph_expiry=day(truck.get('vervaldatum_tachograaf')),
            insured=yes_or_no(truck.get('wam_verzekerd')),
            exported=yes_or_no(truck.get('export_indicator')),
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:  # the register changed its answers
        raise RegisterUnavailable('We could not understand the register. Please tell Reliant Carriers.') from error


# Country code: (the register's name, how to ask it)
REGISTERS = {
    'NL': ('RDW, Netherlands', netherlands),
}


def can_check(country_code):
    return country_code in REGISTERS


def look_up(country_code, registration_number):
    """Returns (register name, Record), with None instead of the Record when it isn't registered."""
    name, register = REGISTERS[country_code]
    # Registers store "12-ABC-3" as "12ABC3"
    return name, register(re.sub(r'[^A-Z0-9]', '', registration_number.upper()))
