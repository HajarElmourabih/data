import json, os, urllib.request
from neo4j import GraphDatabase

MODEL = "llama3.2:latest"
HINTS = {
    "Demographie": "informations sur les personnes (sexe, naissance, adresse)",
    "Soins cliniques": "consultations, diagnostics, observations, procedures, allergies, plans de soins",
    "Medicaments": "medicaments, prescriptions, fournitures medicales",
    "Facturation et assurance": "payeurs, assurances, couverture, couts de prise en charge",
    "Organisation": "hopitaux, organisations et professionnels de sante",
    "Genomique": "variants genetiques, ADN",
    "Imagerie": "images medicales, etudes d'imagerie, DICOM",
    "Donnees brutes FHIR": "ressources FHIR en JSON, tous types melanges",
}


def ask(prompt):
    body = json.dumps({"model": MODEL, "prompt": prompt, "format": "json", "stream": False,
                       "options": {"temperature": 0, "num_ctx": 1024}}).encode()
    req = urllib.request.Request("http://localhost:11434/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(json.loads(r.read())["response"])


driver = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
with driver.session() as s:
    concepts = [r["n"] for r in s.run("MATCH (c:Concept) RETURN c.name AS n ORDER BY n")]
    tables = s.run("""MATCH (t:LHTable)
                      OPTIONAL MATCH (t)-[:HAS_COLUMN]->(k:LHLakeColumn)
                      WITH t, collect(k.name) AS cols
                      OPTIONAL MATCH (t)-[:HAS_CONCEPT]->(c:Concept)
                      RETURN t.name AS name, t.layer AS layer, cols, c.name AS regle ORDER BY name""").data()
    liste = "\n".join(f"- {c} : {HINTS.get(c, '')}" for c in concepts)
    accord, desaccords, invalides = 0, [], []
    for t in tables:
        short = t["name"].split(".", 1)[1]
        prompt = ("Tu classes les tables d'un data lakehouse de sante (donnees fictives).\n"
                  f"Table: {short} (couche {t['layer']})\n"
                  f"Colonnes: {', '.join(t['cols'][:20])}\n\n"
                  "Choisis UN SEUL domaine dans cette liste fermee :\n" + liste + "\n\n"
                  'Reponds uniquement en JSON de la forme {"domaine": "<nom exact du domaine choisi>"}')
        choix = None
        for _ in range(2):
            try:
                v = str(ask(prompt).get("domaine", "")).strip()
            except Exception as e:
                print("erreur Ollama :", type(e).__name__)
                v = ""
            if v in concepts:
                choix = v
                break
        if not choix:
            invalides.append(t["name"])
            print(f"{t['name']:36s} reponse invalide")
            continue
        s.run("MATCH (t:LHTable {name:$t}), (c:Concept {name:$c}) "
              "MERGE (t)-[r:HAS_CONCEPT_LLM]->(c) SET r.source='llm', r.model=$m",
              t=t["name"], c=choix, m=MODEL)
        ok = choix == t["regle"]
        accord += ok
        if not ok:
            desaccords.append((t["name"], t["regle"], choix))
        print(f"{t['name']:36s} llm={choix:26s} regle={t['regle']:26s} {'OK' if ok else 'DESACCORD'}")
    n = len(tables)
    print("\n== COMPARAISON")
    print(f"accord LLM/regle : {accord}/{n} ({100*accord/n:.0f} %)")
    print("reponses invalides :", invalides or "aucune")
    for d in desaccords:
        print("DESACCORD", d)
driver.close()
