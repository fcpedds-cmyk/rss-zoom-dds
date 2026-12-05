from datetime import datetime, timezone
import email.utils
import mimetypes
import re
from urllib.parse import urljoin
from xml.sax.saxutils import escape
from bs4 import BeautifulSoup
import requests

URL = "https://deodat.mon-ent-occitanie.fr/lycee/actualites/zoom/blog.do"
FICHIER_SORTIE = "flux.xml"

MOIS_FR = {
    "janvier": 1,
    "février": 2,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "août": 8,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "décembre": 12,
    "decembre": 12,
}

headers = {"User-Agent": "Mozilla/5.0"}

reponse = requests.get(URL, headers=headers, timeout=15)
reponse.raise_for_status()

soup = BeautifulSoup(reponse.text, "html.parser")
articles = soup.select(
    "#js-listeArticles ul.list-enhanced1 > li.list-enhanced1__item"
)

items_xml = []
fallback_rfc2822 = email.utils.format_datetime(datetime.now(timezone.utc))


def extraire_date_rfc2822(texte):
  m = re.search(
      r"publié\s+le\s+(?:[a-zàéèêëîïôùûüç]+\s+)?(\d{1,2})\s+([a-zàéèêëîïôùûüç]+)\s+(\d{4})(?:\s+(\d{2}):(\d{2}))?",
      texte,
      flags=re.IGNORECASE,
  )
  if not m:
    return fallback_rfc2822

  jour = int(m.group(1))
  mois = MOIS_FR.get(m.group(2).lower())
  annee = int(m.group(3))
  heure = int(m.group(4)) if m.group(4) else 12
  minute = int(m.group(5)) if m.group(5) else 0

  if not mois:
    return fallback_rfc2822

  dt = datetime(annee, mois, jour, heure, minute, tzinfo=timezone.utc)
  return email.utils.format_datetime(dt)


def nettoyer_description(texte_item, titre):
  texte = re.sub(r"\s+", " ", texte_item).strip()
  if texte.startswith(titre):
    texte = texte[len(titre) :].strip()

  texte = re.sub(r"^\d+\s+(?=Par\b)", "", texte)

  m_maj = re.search(
      r"Mis à jour le\s+[a-zàéèêëîïôùûüç]+\s+\d{1,2}\s+[a-zàéèêëîïôùûüç]+\s+\d{4}(?:\s+\d{2}:\d{2})?\s*",
      texte,
      flags=re.IGNORECASE,
  )
  if m_maj:
    texte = texte[m_maj.end() :].strip()
  else:
    m_pub = re.search(
        r"publié le\s+[a-zàéèêëîïôùûüç]+\s+\d{1,2}\s+[a-zàéèêëîïôùûüç]+\s+\d{4}(?:\s+\d{2}:\d{2})?\s*",
        texte,
        flags=re.IGNORECASE,
    )
    if m_pub:
      texte = texte[m_pub.end() :].strip()

  return texte or titre


def extraire_image(article_soup):
  for img in article_soup.select("img"):
    src = (
        img.get("src")
        or img.get("data-src")
        or img.get("data-lazy-src")
        or ""
    ).strip()
    if not src or src.startswith("data:"):
      continue
    url_img = urljoin(URL, src)
    # Ignore les petites icônes ou avatars si détectables
    if any(
        mot in url_img.lower()
        for mot in ["icon", "logo", "avatar", "spacer", "pixel"]
    ):
      continue
    mime_type, _ = mimetypes.guess_type(url_img.split("?")[0])
    if not mime_type or not mime_type.startswith("image/"):
      mime_type = "image/jpeg"
    return url_img, mime_type
  return None, None


for art in articles:
  titre_balise = art.select_one("h2")
  lien_balise = art.select_one("h2 a") or art.select_one("a")

  titre = (
      titre_balise.get_text(" ", strip=True) if titre_balise else "Sans titre"
  )
  lien = (
      urljoin(URL, lien_balise["href"])
      if lien_balise and lien_balise.has_attr("href")
      else URL
  )

  texte_brut = art.get_text(" ", strip=True)
  pub_date = extraire_date_rfc2822(texte_brut)
  description_texte = nettoyer_description(texte_brut, titre)
  image_url, image_type = extraire_image(art)

  if image_url:
    enclosure_xml = (
        f'\n      <enclosure url="{escape(image_url)}" length="0"'
        f' type="{escape(image_type)}" />'
    )
    description_html = (
        f'<p><img src="{escape(image_url)}" alt="{escape(titre)}" /></p><p>{escape(description_texte)}</p>'
    )
    description_xml = f"<![CDATA[{description_html}]]>"
  else:
    enclosure_xml = ""
    description_xml = escape(description_texte)

  items_xml.append(f"""    <item>
      <title>{escape(titre)}</title>
      <link>{escape(lien)}</link>
      <guid isPermaLink="true">{escape(lien)}</guid>
      <pubDate>{pub_date}</pubDate>{enclosure_xml}
      <description>{description_xml}</description>
    </item>""")

rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Lycée Déodat de Séverac - Blog ZOOM</title>
    <link>{escape(URL)}</link>
    <description>Actualités de la rubrique ZOOM du lycée Déodat de Séverac</description>
    <language>fr</language>
    <lastBuildDate>{fallback_rfc2822}</lastBuildDate>
{chr(10).join(items_xml)}
  </channel>
</rss>
"""

with open(FICHIER_SORTIE, "w", encoding="utf-8") as f:
  f.write(rss_xml)

print(f"Fichier '{FICHIER_SORTIE}' mis à jour avec {len(articles)} article(s).")