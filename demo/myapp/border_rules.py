"""
Which papers a truck needs to cross borders, for any list of countries.

Nobody publishes one list for the whole world. So every trip gets the papers that borders ask for everywhere, and
the agreement a country has signed (EU, East African Community, Mercosur, TIR and so on) changes or adds to them.

Every paper says where the rule comes from. official=True means the rule was read in that source, which is a
government, a treaty office or the body that runs the scheme. Everything else is general practice, and the app tells
people to confirm it. When a rule changes: change it here, and the date in CHECKED.

A paper's code is saved with a trip (see TripPaper), so don't rename codes.
"""
from dataclasses import dataclass

CHECKED = '2026-12-25'

SOURCES = {
    'uk_truck': ('GOV.UK: HGV and trailer documents', 'https://www.gov.uk/guidance/vehicle-documents-required-for-international-road-haulage'),
    'uk_driver': ('GOV.UK: HGV driver documents', 'https://www.gov.uk/guidance/driver-documents-required-for-international-road-haulage'),
    'uk_tacho': ('GOV.UK: tachograph rules', 'https://www.gov.uk/guidance/drivers-hours-goods-vehicles/4-tachograph-rules'),
    'uk_gmr': ('GOV.UK: Goods Vehicle Movement Service', 'https://www.gov.uk/guidance/check-how-to-move-goods-through-ports-that-use-the-goods-vehicle-movement-service'),
    'ecmt': ('GOV.UK: ECMT permits', 'https://www.gov.uk/guidance/ecmt-international-road-haulage-permits'),
    'eu': ('Regulation (EC) 1072/2009', 'https://eur-lex.europa.eu/eli/reg/2009/1072/oj/eng'),
    'cmr': ('UN Treaty Collection: CMR', 'https://treaties.un.org/doc/Publication/MTDSG/Volume%20I/Chapter%20XI/XI-B-11.en.pdf'),
    'tir': ('Norwegian Customs: TIR countries', 'https://www.toll.no/en/corporate/transport-and-customs-warehouse/tir---transports-internationaux-routiers/contracting-parties-to-the-tir-convention'),
    'sct': ('KRA: Single Customs Territory manual', 'https://www.kra.go.ke/images/publications/SCT-Procedure-Manual-2022---e-Version.pdf'),
    'c28': ('KRA: transit vehicle licence C28', 'https://www.kra.go.ke/images/publications/Procedure-for-Licensing-of-Transit-Vehicles-C28.pdf'),
    'yellow': ('COMESA: Yellow Card', 'https://comesa.int/?p=49565'),
    'brown': ('ECOWAS Brown Card', 'https://www.browncard.org/-Etats-Membres-.html'),
    'zw': ('C-BRTA: Zimbabwe handbook (2018)', 'https://cbrta.co.za/uploads/files/2018-05-17-Zimbabwe-Handbook.pdf'),
    'mz': ('C-BRTA: Mozambique handbook', 'https://www.cbrta.co.za/uploads/files/Road-Transport-Operator-Handbook-for-Mozambique.pdf'),
    'mercosur': ('Mercosur resolution 34/19', 'https://medios.presidencia.gub.uy/legal/2022/decretos/07/mtop_936.pdf'),
    'ca': ('CBSA: commercial reporting', 'https://www.cbsa-asfc.gc.ca/prog/aci-manif-ipec/req-exig-eng.html'),
    'us': ('CBP: truck e-manifest', 'https://www.cbp.gov/trade/automated/technical/ace-import-manifest-documentation'),
    'fmcsa': ('FMCSA: cross-border carriers', 'https://www.fmcsa.dot.gov/international-programs/cross-border-operating-requirements-mexico-domiciled-motor-carriers'),
    'mx': ('US Commerce Department: Carta Porte', 'https://www.trade.gov/market-intelligence/mexico-carta-porte-changes-2024'),
    'duca': ('SIECA: DUCA manual', 'https://www.duca.sieca.int/PortalCapturaDUCA/Content/Manual%20de%20usuario%20del%20portal%20de%20captura%20DUCA.pdf'),
    'sa': ('ZATCA: vehicle entry guideline', 'https://zatca.gov.sa/en/HelpCenter/guidelines/Documents/Guideline-for-Vehicle-Entry-into-the-Kingdom.PDF'),
    'acts': ('Singapore Customs: ASEAN transit', 'https://customs.gov.sg/businesses/asean-customs-transit-system/overview'),
    'gms': ('Greater Mekong transport agreement', 'https://greatermekong.org/g/sites/default/files/CBTA-2024/2024%20LAO%20Early%20Harvest%20Brochure%20ENG.pdf'),
    'eaeu': ('Eurasian Economic Commission: navigation seals', 'https://eec.eaeunion.org/en/news/11-fevralya-v-eaes-startuet-obyazatelnoe-primenenie-navigatsionnykh-plomb-dlya-otslezhivaniya-perevo/'),
    'cemac': ('Tchadinfos: consignment letter goes digital', 'https://tchadinfos.com/2026/02/21/cameroun-tchad-le-bnft-dematerialise-la-lvo-et-la-taxe-a-lessieu-pour-fluidifier-le-transport-routier/'),
}

# --- Who has signed what (ISO country codes) ---

EU = set('AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK'.split())
EUROPE = EU | {'IS', 'LI', 'NO', 'CH'}  # one licence for hauliers. Only the EU has no customs papers inside.
UK = {'GB'}
ECMT = EUROPE | set('GB AL AM AZ BA BY GE MD ME MK RS RU TR UA'.split())  # Cyprus and Iceland are taken out below
ECMT -= {'CY', 'IS'}
GREEN_CARD = {'AL', 'AZ', 'MA', 'MD', 'TN', 'TR', 'UA'}  # the ones that ask for the printed card
CMR = set(
    'AF AL AM AT AZ BY BE BA BG HR CY CZ DK EE FI FR GE DE GR HU IR IE IT JO KZ KG LV LB LT LU MT MN ME MA NL MK NO OM PK PL PT '
    'MD RO RU RS SK SI ES SE CH SY TJ TN TR TM UA GB UZ'.split())
TIR = set(  # only the countries where a TIR transport can start or be handled today
    'AL AM AZ AT BE BA BG CN HR CY CZ DK EG EE FI FR GE DE GB GR HU IN IR IQ IE IL IT JO KZ KW KG LV LB LT LU MT MD MN ME MA NL MK '
    'NO OM PK PS PL PT QA RO RU RS SK SI ES SE CH SY TJ TN TM TR UA UZ BY'.split())
EAST_AFRICA = {'KE', 'UG', 'TZ', 'RW', 'BI', 'SS', 'CD'}
YELLOW_CARD = set('KE UG TZ RW BI ET DJ SD CD ZM MW ZW'.split())
BROWN_CARD = set('BJ BF CI GM GH GW GN LR ML NE NG SN SL TG'.split())
CEMAC = {'CM', 'TD', 'CF', 'GA', 'CG', 'GQ'}
MERCOSUR = {'AR', 'BR', 'PY', 'UY'}
SOUTH_AMERICA = MERCOSUR | {'BO', 'CL', 'PE'}  # the land transport agreement behind the Mercosur list
CENTRAL_AMERICA = {'GT', 'SV', 'HN', 'NI', 'CR', 'PA'}
NORTH_AMERICA = {'US', 'CA', 'MX'}
GULF = {'SA', 'AE', 'KW', 'QA', 'BH', 'OM'}
EURASIA = {'RU', 'BY', 'KZ', 'KG', 'AM'}
ASEAN_TRANSIT = {'KH', 'LA', 'MY', 'SG', 'TH', 'VN'}
MEKONG = {'KH', 'LA', 'TH', 'VN', 'CN'}
AFRICA = set(
    'DZ AO BJ BW BF BI CM CF TD CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MW ML MR MA MZ NA NE NG RW SN SL SO ZA SS SD '
    'TZ TG TN UG ZM ZW EH'.split())

# Bridges, tunnels and ferries for trucks. Land borders are already in the countries table.
SEA_LINKS = {
    ('BE', 'GB'), ('BH', 'SA'), ('DE', 'SE'), ('DK', 'SE'), ('EE', 'FI'), ('ES', 'MA'), ('FR', 'GB'), ('FR', 'IE'), ('GB', 'NL'),
    ('GR', 'IT'), ('MY', 'SG'),
}

# Where the main list was read in an official source. Elsewhere the general list is used.
WELL_KNOWN = (EUROPE | UK, EAST_AFRICA, MERCOSUR)

DRIVER, TRUCK, CARGO = 'driver', 'truck', 'cargo'


@dataclass
class Paper:
    """depends: only needed for some trips. Then why says which ones."""
    code: str
    who: str
    name: str
    why: str
    source: str = ''
    official: bool = False
    depends: bool = False
    # The date on the truck or driver record that this paper follows, if the app has one
    expiry: str = ''


def is_well_known(countries):
    return any(set(countries) <= group for group in WELL_KNOWN)


def papers_for(countries, home, name_of):
    """
    countries: the codes in order, from pickup to drop-off. home: where the truck is registered.
    name_of: country names by code. Gives the papers for the driver, then the truck, then the cargo.
    """
    papers, places = [], set(countries)
    start, end = countries[0], countries[-1]
    middle = [code for code in dict.fromkeys(countries[1:-1]) if code not in (start, end)]
    abroad = [code for code in dict.fromkeys(countries) if code != home]

    def add(who, code, name, why, source='', official=False, depends=False, expiry=''):
        papers.append(Paper(code, who, name, why, source, official, depends, expiry))

    def names(codes):
        return ', '.join(name_of[code] for code in codes)

    in_europe, in_eu, in_east_africa = places <= EUROPE, places <= EU, places <= EAST_AFRICA
    european = EUROPE | UK
    # The UK guide is only a source for trips that touch the UK. Elsewhere these are general practice.
    uk_driver, uk_truck = (('uk_driver', True), ('uk_truck', True)) if 'GB' in places else ((), ())

    # --- Driver ---
    if in_europe:
        add(DRIVER, 'passport', 'Passport or national ID card', 'Drivers from outside Europe need a passport.')
    else:
        add(DRIVER, 'passport', 'Passport', 'Valid for the whole trip. Many countries ask for 6 more months.', *uk_driver)
    add(DRIVER, 'licence', 'Driving licence for this truck', 'The original card, in the right class.',
        *uk_driver, expiry='licence_expiry')
    if 'SA' in middle:
        add(DRIVER, 'transit_visa:SA', 'Transit visa for Saudi Arabia', 'For drivers passing through to another country.', 'sa', True)
    add(DRIVER, 'visa', 'Visa or work permit', 'If the nationality of the driver needs one for a country on the way.', depends=True)
    if home in european and places & european:
        add(DRIVER, 'cpc', 'Driver CPC card', 'Shows that the driver is qualified to drive trucks for work.', 'uk_driver', True)
        add(DRIVER, 'tachograph', 'Tachograph card and records',
            'Today and the last 56 days on trips to and from the EU, or 28 days outside it.', 'uk_tacho', True)
    if home in EUROPE:
        add(DRIVER, 'attestation', 'Driver attestation',
            'If the driver is not a citizen of an EU country. The original stays in the truck.', 'eu', True, depends=True)
    if not in_europe:
        add(DRIVER, 'idp', 'International driving permit', 'If a country on the way does not accept the licence.', *uk_driver, depends=True)
    if places & AFRICA:
        add(DRIVER, 'yellow_fever', 'Yellow fever certificate', 'If a country on the way asks for it. Many in Africa do.', depends=True)
    if home in NORTH_AMERICA and places <= NORTH_AMERICA:
        add(DRIVER, 'fast', 'FAST card', 'If the load uses the FAST lane.', 'us', depends=True)

    # --- Truck ---
    add(TRUCK, 'registration', 'Registration papers, truck and trailer', 'The original, or a certified copy.',
        *(('mercosur', True) if places <= MERCOSUR else uk_truck), expiry='registration_expiry')
    add(TRUCK, 'inspection', 'Inspection certificate', 'Shows that the truck is safe to drive.',
        *(('mercosur', True) if places <= MERCOSUR else ()), expiry='inspection_expiry')
    add(TRUCK, 'owner_letter', 'Letter from the owner', 'If the truck is hired, on loan from a bank, or in another name.',
        *(('zw', True) if 'ZW' in places else ()), depends=True)

    # Insurance: one card for the countries that share a scheme, and separate cover for the rest
    insured = set()
    for group, code, name, source, official in (
        (YELLOW_CARD, 'yellow_card', 'COMESA Yellow Card', 'yellow', True),
        (BROWN_CARD, 'brown_card', 'ECOWAS Brown Card', 'brown', True),
        (CEMAC, 'pink_card', 'CEMAC insurance card (carte rose)', '', False),
    ):
        covered = [country for country in abroad if country in group]
        if home in group and covered:
            add(TRUCK, code, name, f'Insurance for damage to others in {names(covered)}. Ask your own insurer.', source, official, expiry='insurance_expiry')
            insured |= set(covered)
    if home in SOUTH_AMERICA and any(code in SOUTH_AMERICA for code in abroad):
        covered = [code for code in abroad if code in SOUTH_AMERICA]
        add(TRUCK, 'mercosur_insurance', 'Mercosur liability insurance certificate', f'Damage to others in {names(covered)}.',
            'mercosur', places <= MERCOSUR, expiry='insurance_expiry')
        add(TRUCK, 'mercosur_cargo_insurance', 'Mercosur cargo insurance certificate', 'Argentina does not ask for it, and Paraguay does the same as the other country.',
            'mercosur', places <= MERCOSUR, depends=True)
        insured |= set(covered)
    covers_europe = european | GREEN_CARD | {'AD', 'BA', 'ME', 'MK', 'RS'}
    covered = [code for code in abroad if code in covers_europe]
    if home in covers_europe and covered:
        if (set(covered) | {home}) & GREEN_CARD:
            add(TRUCK, 'green_card', 'Green Card, printed', 'One for the truck and one for the trailer.', 'uk_truck', 'GB' == home, expiry='insurance_expiry')
        else:
            add(TRUCK, 'insurance', 'Proof of insurance, truck and trailer', f'Valid in {names(covered)}.', *uk_truck, expiry='insurance_expiry')
        insured |= set(covered)
    if 'US' in abroad and home in NORTH_AMERICA:
        add(TRUCK, 'insurance:US', 'US liability insurance (form MCS-90)', 'Trip insurance can be enough inside the border zones.', 'fmcsa')
        insured.add('US')
    for code in abroad:
        if code not in insured:
            official = {'ZW': 'zw', 'MZ': 'mz', 'SA': 'sa'}.get(code, '')
            add(TRUCK, f'insurance:{code}', f'Insurance valid in {name_of[code]}',
                'For damage to others. Often sold at the border.', official, bool(official))

    # Permission to carry goods abroad
    needs_permit = [code for code in abroad]
    if home in EUROPE and places & EUROPE:
        add(TRUCK, 'community_licence', 'EU Community licence, certified copy', 'Swiss trucks carry the Swiss licence. The original stays in the office.', 'eu', True)
        needs_permit = [code for code in needs_permit if code not in european]
    elif home == 'GB':
        add(TRUCK, 'uk_licence', 'UK Licence for the Community, and the operator disc', 'You need a standard international operator licence.', 'uk_truck', True)
        needs_permit = [code for code in needs_permit if code not in EUROPE]
    if home in SOUTH_AMERICA:
        add(TRUCK, 'mercosur_permit', 'Company authorisation and truck permit', 'From your own transport ministry, and accepted by each country on the way.',
            'mercosur', places <= MERCOSUR)
        needs_permit = [code for code in needs_permit if code not in SOUTH_AMERICA]
    if home in EAST_AFRICA and places & EAST_AFRICA:
        add(TRUCK, 'transit_licence', 'Transit goods licence for the truck', 'C28 in Kenya. Needed to carry goods that customs has not released yet.', 'c28', True)
        needs_permit = [code for code in needs_permit if code not in EAST_AFRICA]
    if home in MEKONG and any(code in MEKONG for code in abroad):
        add(TRUCK, 'mekong_permit', 'Mekong road transport permit and temporary admission document',
            'The originals. This scheme was set to end on 31 December 2026, so check that it was extended.', 'gms', True)
        needs_permit = [code for code in needs_permit if code not in MEKONG]
    if 'US' in abroad and home in NORTH_AMERICA:
        add(TRUCK, 'us_authority', 'USDOT number and operating authority', 'FMCSA must approve the carrier before the first trip.', 'fmcsa')
    if 'CA' in abroad and home in NORTH_AMERICA:
        add(TRUCK, 'ca_carrier_code', 'Canadian carrier code', 'Canadian customs gives it to the company, once.', 'ca', True)
    if home in NORTH_AMERICA:
        needs_permit = [code for code in needs_permit if code not in {'US', 'CA'}]
    for code in needs_permit:
        if home in ECMT and code in ECMT:
            add(TRUCK, f'permit:{code}', f'Road permit for {name_of[code]}', 'A permit between the two countries, or an ECMT permit with its log book.', 'ecmt')
        else:
            add(TRUCK, f'permit:{code}', f'Road permit for {name_of[code]}', 'From your own transport authority, if the two countries use permits.')

    # Bringing the truck itself in for a short time
    same_area = next((group for group in (european, {'US', 'CA'}, EAST_AFRICA, SOUTH_AMERICA, MEKONG, EURASIA) if home in group), set())
    for code in abroad:
        if code not in same_area:
            official = {'ZW': 'zw', 'MZ': 'mz'}.get(code, '')
            add(TRUCK, f'temporary_import:{code}', f'Temporary import paper for the truck, {name_of[code]}',
                'Usually given at the border, and handed back when the truck leaves.', official, bool(official))
    if 'ZW' in abroad:
        add(TRUCK, 'zw_guarantee', 'Commercial Vehicle Guarantee, Zimbabwe', 'From a clearing agent in Zimbabwe.', 'zw', True)
        add(TRUCK, 'zw_fees', 'Road access fee and carbon tax, Zimbabwe', 'Paid at the border. Keep the receipts.', 'zw', True)
        add(TRUCK, 'zw_equipment', 'Triangles, extinguisher and reflective tape', 'Zimbabwe asks for two triangles, a fire extinguisher, and white and red tape.', 'zw', True)
        add(TRUCK, 'zw_police', 'Police clearance, truck and trailer', 'If the truck uses the Chirundu border.', 'zw', True, depends=True)
    if 'MZ' in abroad:
        add(TRUCK, 'mz_triangles', 'Two red warning triangles', 'Mozambique also asks for a sign on trucks with a trailer.', 'mz', True)
    if places <= TIR and not in_eu:
        add(TRUCK, 'tir_approval', 'TIR approval certificate for the truck', 'If the load travels under a TIR carnet.', 'tir', True, depends=True)

    # --- Cargo ---
    if places <= SOUTH_AMERICA:
        add(CARGO, 'crt', 'International waybill (CRT)', 'The transport contract used in South America.', 'mercosur', places <= MERCOSUR)
        add(CARGO, 'mic_dta', 'Manifest and transit declaration (MIC/DTA)', 'Customs seals the truck against it.', 'mercosur', places <= MERCOSUR)
    elif start in CMR or end in CMR:
        add(CARGO, 'cmr', 'CMR consignment note', 'Signed by the sender and the carrier. One copy travels with the load.', 'cmr', True)
    elif places & NORTH_AMERICA:
        add(CARGO, 'bill_of_lading', 'Bill of lading', 'The transport contract. One copy travels with the load.')
    elif places <= CEMAC:
        add(CARGO, 'lvo', 'Consignment letter (LVO)', 'Digital since 2026 between Cameroon and Chad.', 'cemac')
    else:
        add(CARGO, 'consignment_note', 'Consignment note', 'Who sends what to whom. One copy travels with the load.')
    add(CARGO, 'invoice', 'Commercial invoice', 'Must match the load and the other papers.' if not in_eu else 'If the load is taxed or controlled, like alcohol.', depends=in_eu)
    add(CARGO, 'packing_list', 'Packing list', 'What is in each package, with weights.', depends=in_eu)

    if in_eu:
        add(CARGO, 'eu_transit', 'Transit declaration (T1 or T2)', 'If customs has not released the goods in the EU yet.', depends=True)
    elif in_east_africa:
        add(CARGO, 'sct_entry', f'Customs entry in {name_of[end]}', 'Made once, in the country the goods go to, before the truck leaves.', 'sct', True)
        add(CARGO, 'sct_t1', 'Exit note or T1 for this truck', 'Your clearing agent makes one for each truck, and customs approves it.', 'sct', True)
        add(CARGO, 'sct_c2', 'Cargo manifest (C2)', 'Customs makes one for each truck.', 'sct', True)
        add(CARGO, 'sct_bond', 'Customs guarantee (bond)', 'One covers the whole way. Ask your clearing agent.', 'sct', True)
    elif places <= SOUTH_AMERICA:
        pass  # MIC/DTA does it
    elif places <= NORTH_AMERICA:
        for code in dict.fromkeys(countries[1:]):
            if code == 'US':
                add(CARGO, 'us_manifest', 'US e-manifest (ACE)', 'Sent to US customs before the truck reaches the border.', 'us', True)
            elif code == 'CA':
                add(CARGO, 'ca_manifest', 'Canadian eManifest', 'Canadian customs must have it at least 1 hour before the truck arrives.', 'ca', True)
            else:
                add(CARGO, 'mx_import', 'Mexican customs entry (pedimento) and DODA', 'Your Mexican customs broker makes them.')
        add(CARGO, 'broker_release', 'Broker entry with PAPS or PARS barcode', 'Links the load to the customs entry.', 'us')
        if 'MX' in places:
            add(CARGO, 'carta_porte', 'Carta Porte', 'For the part inside Mexico. Foreign carriers without an office there may not need it.', 'mx', True, depends=True)
    elif places <= EURASIA:
        add(CARGO, 'eaeu_transit', 'Transit declaration', 'If the goods are from outside the union and not released yet.', depends=True)
    else:
        add(CARGO, 'export', f'Export declaration, {name_of[start]}', 'Made before the truck leaves.')
        if places <= CENTRAL_AMERICA:
            add(CARGO, 'duca_t', 'Transit declaration (DUCA-T)', 'One for the whole way through Central America.', 'duca', True)
        else:
            for code in middle:
                add(CARGO, f'transit:{code}', f'Transit declaration, {name_of[code]}', 'For goods that only pass through.',
                    'sa' if code == 'SA' else '', code == 'SA')
        add(CARGO, 'import', f'Import declaration, {name_of[end]}', 'Made by the buyer or a clearing agent.', 'zw' if end == 'ZW' else '', end == 'ZW')
        if places & UK:
            add(CARGO, 'gmr', 'Goods movement reference (GMR)', 'If the port uses the Goods Vehicle Movement Service.', 'uk_gmr', True, depends=True)
        if places <= TIR:
            add(CARGO, 'tir_carnet', 'TIR carnet', 'Can replace a transit declaration in each country.', 'tir', True, depends=True)
        if places <= ASEAN_TRANSIT:
            add(CARGO, 'asean_transit', 'ASEAN transit document', 'One declaration for all six countries. The trader must be registered.', 'acts', True, depends=True)
    if places & EURASIA:
        add(CARGO, 'navigation_seal', 'Navigation seal', 'Required for some goods in transit since February 2026.', 'eaeu', True, depends=True)
    if not in_eu:
        add(CARGO, 'origin', 'Certificate of origin', 'If the buyer wants the lower duty of a trade agreement.', depends=True)
    if 'ZW' == end:
        add(CARGO, 'zw_conformity', 'Conformity certificate (CBCA)', 'If Zimbabwe lists the goods. Without it they are refused.', 'zw', True, depends=True)
    add(CARGO, 'dangerous', 'Dangerous goods papers', 'If the load is fuel, gas, chemicals or similar. The driver needs training too.', depends=True)
    add(CARGO, 'health', 'Plant, animal or food health certificate', 'If the load is food, plants, wood, animals or animal products.', depends=True)
    order = (DRIVER, TRUCK, CARGO)
    return sorted(papers, key=lambda paper: (order.index(paper.who), paper.depends))
