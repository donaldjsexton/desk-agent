"""Text embeddings via local Ollama embeddinggemma-2. Used by spam triage, dup-post check, lookup."""
import json,math,urllib.request
def embed(texts,query=False):
    if isinstance(texts,str):texts=[texts]
    pre="task: search result | query: " if query else "title: none | text: "
    r=urllib.request.Request("http://127.0.0.1:11434/api/embed",json.dumps({"model":"embeddinggemma-2","input":[pre+t[:3000] for t in texts],"truncate":True}).encode())
    return json.load(urllib.request.urlopen(r,timeout=120))["embeddings"]
def cos(a,b):return sum(x*y for x,y in zip(a,b))/math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))
SPAM=["I noticed your website could rank higher on Google. We offer SEO and backlink services at a low price.","Our marketing agency built a new website design for you, worth a few minutes of your time.","Guest post opportunity, sponsored link placement, boost your traffic fast.","We are a business offering loans, crypto, or product sales. Reply for a quote.","Hello, I am contacting you about a business proposal and partnership."]
LEAD=["Hi, we are getting married next June and love your photos. Are you available on our date?","I would like to book a family portrait session for my kids at the beach.","Looking for an elopement photographer, our venue is in Clearwater. What are your packages?","Can you photograph our engagement session and wedding? Our budget is flexible.","Do you do newborn, maternity or senior portraits? We would like pricing."]
_c={}
def spam_margin(text):
    """>0 leans spam, <0 leans real lead. ~+0.05 or more is worth flagging."""
    if not _c:_c["s"]=embed(SPAM);_c["l"]=embed(LEAD)
    v=embed(text)[0]
    return max(cos(v,x) for x in _c["s"])-max(cos(v,x) for x in _c["l"])
