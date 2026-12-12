

Sources 
- merimee.csv - https://www.data.gouv.fr/datasets/immeubles-proteges-au-titre-des-monuments-historiques-2 
- cavite_* - https://www.georisques.gouv.fr/donnees/bases-de-donnees/inventaire-des-cavites-souterraines
- GEORISQUE_CAVITES_SOUTERRAINES - https://www.data.gouv.fr/datasets/cavites-souterraines-departement-du-loiret
- referentiel-archeologique-de-paris -  https://www.data.gouv.fr/datasets/referentiel-archeologique-de-paris?resource_id=fb42db24-7fe5-4ebd-85ad-d9d153243979
- overpas/overpas_all_castles_caves - https://overpass-turbo.eu/
- wikipedia_query - https://query-next.wikidata.org


---

overpass query:
``` 
[out:json][timeout:300];
(
  area["ISO3166-2"="FR-IDF"];   // Paris + suburbs
  area["ISO3166-2"="FR-45"];    // Loiret (Orléans)
)->.a;
(
  nwr["historic"](area.a);
  nwr["heritage"](area.a);
  nwr["ref:mhs"](area.a);
  nwr["natural"="cave_entrance"](area.a);
  nwr["military"="bunker"](area.a);
  nwr["building"="bunker"](area.a);
  nwr["man_made"="tunnel"](area.a);
);
out center tags;
```

for castles and caves
```
[out:json][timeout:600];
area["ISO3166-1"="FR"][admin_level=2]->.a;
(
  nwr["historic"="castle"](area.a);
  nwr["building"="castle"](area.a);
  nwr["historic"="ruins"]["ruins"="castle"](area.a);
  nwr["castle_type"](area.a);
  nwr["natural"="cave_entrance"](area.a);
  nwr["historic"="cave"](area.a);
);
out center tags;
```

---
WIKI query
```
SELECT ?item ?itemLabel ?typeLabel ?coord ?inception ?dissolved ?merimee WHERE {
  VALUES ?region { wd:Q13917 wd:Q12574 }   # Île-de-France, Loiret
  ?item wdt:P131+ ?region ; wdt:P625 ?coord .
  { ?item wdt:P1435 [] } UNION { ?item wdt:P380 [] } UNION {
    VALUES ?t { wd:Q23413 wd:Q751876 wd:Q35509 wd:Q12280 wd:Q474
                wd:Q57821 wd:Q839954 wd:Q109607 wd:Q91122 wd:Q44377 }
    ?item wdt:P31 ?t }
  OPTIONAL { ?item wdt:P31 ?type }
  OPTIONAL { ?item wdt:P571 ?inception }   # built
  OPTIONAL { ?item wdt:P576 ?dissolved }   # destroyed / ended
  OPTIONAL { ?item wdt:P380 ?merimee }     # links to Mérimée
  SERVICE wikibase:label { bd:serviceParam wikibase:language "fr,en". }
}
```