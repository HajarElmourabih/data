import json, os, urllib.request
from neo4j import GraphDatabase

MODEL = "llama3.2:latest"
def ask(prompt):
    body = json.dumps({"model": MODEL, "prompt": prompt, "format": "json", "stream": False,
                       "options": {"temperature": 0, "num_ctx": 1024}}).encode()
    req = urllib.request.Request("http://localhost:11434/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(json.loads(r.read())["response"])

d = GraphDatabase.driver("bolt://localhost:7687", auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
with d.session() as s:
    concepts = [r["n"] for r in s.run("MATCH (c:Concept) RETURN c.name AS n ORDER BY n")]
    cols = [r["n"] for r in s.run("MATCH (:LHTable {name:'synthea.patients'})-[:HAS_COLUMN]->(k) RETURN k.name AS n")]
    prompt = ("Table: patients. Colonnes: " + ", ".join(cols) + ".\n"
              "Reponds avec EXACTEMENT un de ces mots, recopie-le sans le modifier : " + " | ".join(concepts) +
              '\nFormat: {"domaine": "..."}')
    v = ""
    for _ in range(3):
        v = str(ask(prompt).get("domaine", "")).strip()
        if v in concepts:
            break
    print("reponse :", v, "| valide :", v in concepts)
    if v in concepts:
        s.run("MATCH (t:LHTable {name:'synthea.patients'}), (c:Concept {name:$c}) "
              "MERGE (t)-[r:HAS_CONCEPT_LLM]->(c) SET r.source='llm', r.model=$m, r.essai='cible'", c=v, m=MODEL)
d.close()
