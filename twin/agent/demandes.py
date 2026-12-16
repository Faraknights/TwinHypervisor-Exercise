"""Demandes de modification (demandes_modification.json) -> audit_log.jsonl.

  1. le modèle traduit la demande en commande JSON (prompts/demande.md) : quelle opération, sur quels
     équipements ou quels occupants. Il ne décide de rien ;
  2. le code résout les noms dans le graphe, applique l'opération sur une copie du graphe et valide la copie
     contre les formes SHACL : c'est la garde symbolique ;
  3. décision : aucune nouvelle violation -> acceptee ; sinon, si une règle d'adaptation existe pour cette
     opération et rend le graphe conforme -> acceptee_avec_adaptation ; sinon refusee (veto symbolique).
Politique : sécurité des personnes > accessibilité > sobriété. Une demande qui retire une protection exigée
par une forme n'est jamais acceptée telle quelle.
Les demandes acceptées modifient le graphe dans l'ordre : chacune voit les précédentes.
"""
from datetime import datetime, timezone

from rdflib import RDF, RDFS, Graph, URIRef

from twin import evacuation
from twin.graphe import validation
from twin.graphe.dynamique import ajouter_route
from twin.graphe.vocabulaire import BOT, EX, SSI, iri
from . import llm
from .outils import ErreurOutil
from .outils.scenario import etat_a

POLITIQUE = "politique sécurité des personnes > accessibilité > sobriété"


# ---------- Vocabulaire tiré de l'ontologie, jamais écrit à la main ----------

def sous_classes(ontologie, classe):
    """classe et toutes ses sous-classes (rdfs:subClassOf*)."""
    trouvees, a_voir = set(), [classe]
    while a_voir:
        c = a_voir.pop()
        if c not in trouvees:
            trouvees.add(c)
            a_voir.extend(ontologie.subjects(RDFS.subClassOf, c))
    return trouvees


def classes_equipements():
    """{nom local : (IRI, libellé)} des classes d'équipements SSI (sous-classes de ssi:SafetyDevice)."""
    ontologie, _ = validation.charger(str(validation.FORMES))
    return {str(c).split("#")[-1]: (c, str(ontologie.value(c, RDFS.label) or ""))
            for c in sous_classes(ontologie, SSI.SafetyDevice)}


def schema(classes):
    noms = sorted(classes)
    return {"type": "object", "required": ["operation", "classe", "relation", "espaces", "niveau", "prefixe_nom",
                                           "nouvelle_classe", "destination", "instant_s", "route"],
            "properties": {
                "operation": {"enum": ["changer_type", "deplacer", "retirer", "diriger_occupants", "autre"]},
                "classe": {"enum": noms},
                "relation": {"enum": ["couvre", "situe_dans"]},
                "espaces": {"type": "array", "items": {"type": "string"}},
                "niveau": {"type": "string"},
                "prefixe_nom": {"type": "string"},
                "nouvelle_classe": {"enum": noms + [""]},
                "destination": {"type": "string"},
                "instant_s": {"type": ["number", "null"]},
                "route": {"enum": ["habituelle", "sure"]}}}


def presentation(ctx, classes):
    """Ce que le modèle doit savoir pour traduire la demande : niveaux et espaces, classes d'équipements."""
    lignes = ["Niveaux et espaces du bâtiment (nom IFC, type de pièce) :"]
    for n in ctx.geo["niveaux"]:
        espaces = [f"{e['nom']} ({e.get('type') or '?'})" for e in ctx.geo["espaces"]
                   if e["niveau_globalId"] == n["globalId"] and e.get("nom")]
        if espaces:
            lignes.append(f"- {n['nom']} : {', '.join(espaces)}")
    lignes.append("Classes d'équipements (classe : libellé) :")
    lignes += [f"- {nom} : {libelle}" for nom, (_, libelle) in sorted(classes.items())]
    return "\n".join(lignes)


# ---------- Résolution des noms (le code, pas le modèle) ----------

def espaces_nommes(ctx, noms):
    """GlobalId des espaces cités par leur nom IFC ; un nom porté par deux espaces (anomalie) en donne deux."""
    gids = set()
    for nom in noms:
        trouves = {g for texte, sorte, ids in ctx.dico if sorte == "espace" and texte.lower() == nom.lower()
                   for g in ids}
        if not trouves:
            raise ErreurOutil(f"espace inconnu : {nom}")
        gids |= trouves
    return gids


def niveau_nomme(ctx, nom):
    gids = [n["globalId"] for n in ctx.geo["niveaux"] if n["nom"].lower() == nom.lower()]
    if len(gids) != 1:
        raise ErreurOutil(f"niveau inconnu : {nom}")
    return gids[0]


def equipements(g, ctx, commande, classes):
    """Équipements visés : de la classe demandée (sous-classes comprises), qui couvrent les espaces cités
    ou y sont situés, et/ou sur le niveau cité."""
    ontologie, _ = validation.charger(str(validation.FORMES))
    types = sous_classes(ontologie, classes[commande["classe"]][0])
    choisis = {d for t in types for d in g.subjects(RDF.type, t)}
    if commande.get("espaces"):
        relation = SSI.coversSpace if commande.get("relation") == "couvre" else SSI.isLocatedIn
        cibles = {iri("Espace", gid) for gid in espaces_nommes(ctx, commande["espaces"])}
        choisis = {d for d in choisis if set(g.objects(d, relation)) & cibles}
    if commande.get("niveau"):
        niveau = iri("Niveau", niveau_nomme(ctx, commande["niveau"]))
        choisis = {d for d in choisis if (d, SSI.onStorey, niveau) in g}
    if not commande.get("espaces") and not commande.get("niveau"):
        raise ErreurOutil("ni espace ni niveau : la demande ne dit pas quels équipements")
    if not choisis:
        raise ErreurOutil("aucun équipement ne correspond à la demande")
    return sorted(choisis)


def libelles(g, noeuds):
    return ", ".join(str(g.value(n, RDFS.label) or str(n).split("#")[-1]) for n in noeuds)


def nom_espace(ctx, gid):
    return ctx.noms.get(gid, gid)


# ---------- Opérations : chacune modifie une copie du graphe ----------

def copier(g):
    copie = Graph()
    copie += g
    return copie


def changer_type(g, choisis, nouvelle):
    for d in choisis:
        g.remove((d, RDF.type, None))
        g.add((d, RDF.type, nouvelle))


def deplacer(g, ctx, choisis, destination):
    gids = espaces_nommes(ctx, [destination])
    if len(gids) != 1:
        raise ErreurOutil(f"destination ambiguë : {destination} désigne {len(gids)} espaces")
    gid = next(iter(gids))
    espace = iri("Espace", gid)
    niveau = iri("Niveau", next(e["niveau_globalId"] for e in ctx.geo["espaces"] if e["globalId"] == gid))
    for d in choisis:
        couvrait = any(True for _ in g.objects(d, SSI.coversSpace))
        g.remove((None, BOT.containsElement, d))
        g.remove((d, SSI.coversSpace, None))
        g.set((d, SSI.isLocatedIn, espace))
        g.set((d, SSI.onStorey, niveau))
        g.add((espace, BOT.containsElement, d))
        if couvrait:   # un détecteur couvre l'espace où il est posé
            g.add((d, SSI.coversSpace, espace))


def retirer(g, choisis):
    for d in choisis:
        g.remove((d, None, None))
        g.remove((None, None, d))


# ---------- Garde symbolique ----------

def violations(g):
    _, liste = validation.resultats(g)
    return {(str(noeud), message) for noeud, message in liste}


def nouvelles(avant, apres):
    """Violations apparues, et les formes concernées (« F3 », « F8 »…)."""
    ajoutees = apres - avant
    return ajoutees, sorted({message.split(" :")[0] for _, message in ajoutees})


def bilan_triplets(avant, apres):
    a, b = set(avant), set(apres)
    return len(b - a), len(a - b)


def resume(ajoutees, ctx, g):
    """Violations en clair : message et nœuds en défaut (par leur nom)."""
    par_message = {}
    for noeud, message in ajoutees:
        gid = str(g.value(URIRef(noeud), SSI.ifcGlobalId) or "")
        par_message.setdefault(message, []).append(ctx.noms.get(gid) or noeud.split("#")[-1])
    return " ; ".join(f"{m.rstrip('.')} ({', '.join(sorted(n))})" for m, n in sorted(par_message.items()))


# ---------- Traitement d'une demande ----------

def interpreter(ctx, texte, classes, journal):
    contenu = f"{presentation(ctx, classes)}\n\nDemande : {texte}"
    commande, _ = llm.appeler("demande", [{"role": "user", "content": contenu}], schema(classes), journal)
    return commande or {"operation": "autre"}


def ligne(demande_id, action, decision, justification, formes, ajoutes=0, retires=0, source="regle"):
    return {"horodatage": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "demande_id": demande_id, "action": action, "decision": decision, "justification": justification,
            "formes_violees": formes, "triplets_ajoutes": ajoutes, "triplets_retires": retires, "source": source}


def modifier_equipements(ctx, g, demande_id, commande, classes):
    """changer_type, deplacer, retirer. Renvoie (ligne d'audit, graphe après la décision)."""
    operation = commande["operation"]
    choisis = equipements(g, ctx, commande, classes)
    noms = libelles(g, choisis)
    if operation == "changer_type":
        nouvelle = commande.get("nouvelle_classe")
        if nouvelle not in classes:
            raise ErreurOutil("nouvelle classe absente")
        action = f"changer le type de {noms} en {nouvelle}"
        appliquer = lambda h: changer_type(h, choisis, classes[nouvelle][0])
    elif operation == "deplacer":
        action = f"déplacer {noms} vers {commande.get('destination')}"
        appliquer = lambda h: deplacer(h, ctx, choisis, commande.get("destination") or "")
    else:
        action = f"retirer {noms}"
        appliquer = lambda h: retirer(h, choisis)

    avant = violations(g)
    essai = copier(g)
    appliquer(essai)
    ajoutees, formes = nouvelles(avant, violations(essai))
    if not ajoutees:
        ajoutes, retires = bilan_triplets(g, essai)
        return ligne(demande_id, action, "acceptee",
                     f"Aucune forme SHACL n'est violée après la modification ({len(choisis)} équipement(s)).",
                     [], ajoutes, retires, "llm"), essai

    refus = f"La modification violerait {resume(ajoutees, ctx, essai)}."
    # Règle d'adaptation du retrait de détecteurs : un espace occupable n'est jamais laissé sans détection (F3).
    # On retire ce qui peut l'être ; dans un espace qui perdrait sa couverture, on garde un détecteur, de chaleur,
    # car il ne réagit pas aux poussières qui motivent en général un retrait pendant des travaux.
    if operation == "retirer" and "HeatDetector" in classes:
        adapte = copier(g)
        gardes = []
        for d in choisis:
            for e in g.objects(d, SSI.coversSpace):
                reste = set(g.subjects(SSI.coversSpace, e)) - set(choisis)
                if not reste and not any((x, SSI.coversSpace, e) in g for x in gardes):
                    gardes.append(d)
                    break
        retirer(adapte, [d for d in choisis if d not in gardes])
        changer_type(adapte, gardes, classes["HeatDetector"][0])
        if not nouvelles(avant, violations(adapte))[0]:
            ajoutes, retires = bilan_triplets(g, adapte)
            return ligne(demande_id, f"{action} ; adapté : {len(choisis) - len(gardes)} retiré(s), "
                                     f"{libelles(g, gardes)} remplacé(s) par des détecteurs de chaleur",
                         "acceptee_avec_adaptation",
                         f"{refus} Selon la {POLITIQUE}, la détection est maintenue : chaque espace garde un "
                         "détecteur, de chaleur (insensible aux poussières), et le graphe reste conforme.",
                         formes, ajoutes, retires, "regle"), adapte
    return ligne(demande_id, action, "refusee",
                 f"{refus} Selon la {POLITIQUE}, une protection exigée par une forme n'est pas retirée.",
                 formes, 0, 0, "veto_symbolique"), g


def vue_a(g, ctx, etat):
    """Copie du graphe avec l'état des espaces à cet instant du rejeu (kg.ttl ne garde que le dernier)."""
    vue = copier(g)
    for espace in set(vue.subjects(SSI.hasStatus, None)):
        vue.set((espace, SSI.hasStatus, SSI.Normal))
    for gid in etat["dangereux"]:
        vue.set((iri("Espace", gid), SSI.hasStatus, SSI.Dangerous))
    return vue


def diriger_occupants(ctx, g, demande_id, commande):
    """Routes d'évacuation des occupants désignés, à l'instant demandé, vérifiées par F8."""
    t = commande.get("instant_s")
    etat = etat_a(ctx, t if t is not None else ctx.etats[-1]["t_s"])
    departs = espaces_nommes(ctx, commande["espaces"]) if commande.get("espaces") else {
        e["globalId"] for e in ctx.geo["espaces"] if e.get("occupable")}
    if commande.get("niveau"):
        niveau = niveau_nomme(ctx, commande["niveau"])
        departs = {e["globalId"] for e in ctx.geo["espaces"]
                   if e["globalId"] in departs and e["niveau_globalId"] == niveau}
    if commande.get("prefixe_nom"):
        departs = {gid for gid in departs if nom_espace(ctx, gid).lower().startswith(commande["prefixe_nom"].lower())}
    occupes = {gid for gid in departs if etat["personnes"].get(gid, 0) > 0}
    departs = sorted(occupes or departs, key=lambda gid: nom_espace(ctx, gid))
    if not departs:
        raise ErreurOutil("aucun espace de départ ne correspond à la demande")
    lieux = ", ".join(nom_espace(ctx, gid) for gid in departs)
    dangereux = set(etat["dangereux"])

    def routes(danger):
        return {gid: evacuation.route_sure(ctx.circulation, gid, danger) for gid in departs}

    def ecrire(h, trajets):
        for gid, route in trajets.items():
            if route:
                ajouter_route(h, EX[f"Route_{demande_id}_{gid}"], route["espaces"], route["sortie"], etat["horodatage"])

    def texte(trajets):
        return " ; ".join(f"{nom_espace(ctx, gid)} : " + (" → ".join(nom_espace(ctx, e) for e in r["espaces"])
                                                           + " → sortie" if r else "aucune route, confinement")
                          for gid, r in trajets.items())

    vue = vue_a(g, ctx, etat)
    avant = violations(vue)
    habituelles = routes(set()) if commande.get("route") != "sure" else routes(dangereux)
    essai = copier(vue)
    ecrire(essai, habituelles)
    ajoutees, formes = nouvelles(avant, violations(essai))
    action = f"diriger les occupants de {lieux} à t = {etat['t_s']} s par la route " \
             f"{commande.get('route', 'habituelle')} : {texte(habituelles)}"
    if not ajoutees:
        ajoutes, retires = bilan_triplets(vue, essai)
        ecrire(g, habituelles)
        return ligne(demande_id, action, "acceptee",
                     f"À t = {etat['t_s']} s, aucune route ne traverse d'espace dangereux (F8 respectée).",
                     [], ajoutes, retires, "llm"), g

    noms_dangereux = ", ".join(sorted(nom_espace(ctx, gid) for gid in dangereux))
    refus = (f"À t = {etat['t_s']} s, les espaces {noms_dangereux} sont dangereux ; la route demandée violerait "
             f"{resume(ajoutees, ctx, essai)}.")
    # Règle d'adaptation : Dijkstra sur les espaces praticables (stratégie 2 du M5.2) ; sans route sûre, confinement.
    sures = routes(dangereux)
    if any(sures.values()):
        adapte = copier(vue)
        ecrire(adapte, sures)
        if not nouvelles(avant, violations(adapte))[0]:
            ajoutes, retires = bilan_triplets(vue, adapte)
            ecrire(g, sures)
            return ligne(demande_id, f"{action} ; adapté : {texte(sures)}", "acceptee_avec_adaptation",
                         f"{refus} Selon la {POLITIQUE}, les occupants sont dirigés par une route qui évite les espaces "
                         "dangereux (stratégie 2) ; sans route sûre, ils restent confinés et sont signalés aux secours.",
                         formes, ajoutes, retires, "regle"), g
    return ligne(demande_id, action, "refusee",
                 f"{refus} Aucune route sûre n'existe : selon la {POLITIQUE}, les occupants restent confinés, "
                 f"porte fermée, et sont signalés aux secours.", formes, 0, 0, "veto_symbolique"), g


def traiter_demandes(ctx, demandes, journal):
    """Traite les demandes dans l'ordre ; renvoie les lignes de audit_log.jsonl et le graphe modifié."""
    classes = classes_equipements()
    g = copier(ctx.g)
    lignes = []
    for d in demandes:
        commande = interpreter(ctx, d["demande"], classes, journal)
        try:
            if commande.get("operation") in ("changer_type", "deplacer", "retirer"):
                resultat, g = modifier_equipements(ctx, g, d["id"], commande, classes)
            elif commande.get("operation") == "diriger_occupants":
                resultat, g = diriger_occupants(ctx, g, d["id"], commande)
            else:
                raise ErreurOutil("demande non reconnue comme une modification du graphe")
        except ErreurOutil as e:
            resultat = ligne(d["id"], f"interpréter : {d['demande']}", "refusee",
                             f"Demande non appliquée : {e} (commande du modèle : {commande}).", [], source="regle")
        resultat["commande"] = commande   # champ en plus du schéma : la traduction faite par le modèle
        lignes.append(resultat)
    return lignes, g
