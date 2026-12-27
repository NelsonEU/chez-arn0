import json
from decimal import Decimal
from xml.etree import ElementTree

import pytest
from django.utils import timezone

from content.models import Category, Ingredient, IngredientGroup, MenuItem

from .factories import make_complete_recipe

pytestmark = pytest.mark.django_db

INDEX_HTML = "<!DOCTYPE html><html><head><meta charset=\"utf-8\"></head><body><div id=\"root\"></div></body></html>"


@pytest.fixture(autouse=True)
def frontend_dist(settings, tmp_path):
    (tmp_path / "index.html").write_text(INDEX_HTML)
    settings.FRONTEND_DIST = tmp_path
    settings.SITE_URL = "https://chez.example"


def published_recipe(**overrides):
    recipe = make_complete_recipe(**overrides)
    recipe.published_at = timezone.now()
    recipe.save(update_fields=["published_at"])
    return recipe


def test_home_gets_site_defaults(client):
    response = client.get("/")

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Chez Arnaud — Recettes</title>" in html
    assert '<meta property="og:image" content="https://chez.example/images/me_cook.png" />' in html
    assert '<link rel="canonical" href="https://chez.example/" />' in html
    assert '<h1 class="page-title">Mes recettes</h1>' in html


def test_recipe_page_gets_its_own_share_tags(client):
    recipe = published_recipe(slug="fondue", title="Fondue", description="Bœuf & bouillon.")

    response = client.get("/recettes/fondue")

    html = response.content.decode()
    assert response.status_code == 200
    assert "<title>Chez Arnaud — Fondue</title>" in html
    assert '<meta property="og:description" content="Bœuf &amp; bouillon." />' in html
    assert f'<meta property="og:image" content="https://chez.example{recipe.image.url}" />' in html
    assert '<meta property="og:type" content="article" />' in html


def json_ld(html):
    start = html.index('<script type="application/ld+json">') + len('<script type="application/ld+json">')
    return json.loads(html[start : html.index("</script>", start)])


def test_recipe_page_has_recipe_structured_data(client):
    recipe = published_recipe(
        slug="fondue", title="Fondue", servings="4 personnes", prep_minutes=20, cook_minutes=90, cuisine="Suisse"
    )
    group = IngredientGroup.objects.create(recipe=recipe, name="Marinade", order=1)
    Ingredient.objects.create(group=group, prefix="Jus d'", count=Decimal("0.50"), label="citron", order=1)
    Ingredient.objects.create(group=group, count=Decimal("800.00"), unit="g", label="de bœuf", note="filet", order=2)
    Ingredient.objects.create(group=group, label="Sel, poivre", order=3)

    data = json_ld(client.get("/recettes/fondue").content.decode())

    assert data["@type"] == "Recipe"
    assert data["name"] == "Fondue"
    assert data["recipeYield"] == "4 personnes"
    assert data["recipeCuisine"] == "Suisse"
    assert (data["prepTime"], data["cookTime"], data["totalTime"]) == ("PT20M", "PT90M", "PT110M")
    assert data["datePublished"] == recipe.published_at.date().isoformat()
    assert data["image"] == [f"https://chez.example{recipe.image.url}"]
    # make_complete_recipe adds "Flour" in its own (first) group
    assert data["recipeIngredient"] == ["Flour", "Jus d'½ citron", "800 g de bœuf — filet", "Sel, poivre"]
    assert data["url"] == "https://chez.example/recettes/fondue"
    assert data["recipeInstructions"] == [
        {"@type": "HowToStep", "text": "Mix it.", "url": "https://chez.example/recettes/fondue#etape-1"}
    ]


def test_recipe_structured_data_totals_whichever_time_is_set(client):
    published_recipe(slug="tarte", cook_minutes=45)

    data = json_ld(client.get("/recettes/tarte").content.decode())

    assert "prepTime" not in data
    assert (data["cookTime"], data["totalTime"]) == ("PT45M", "PT45M")


def test_structured_data_cannot_close_its_script_tag(client):
    published_recipe(slug="evil", title="</script><script>alert(1)</script>")

    html = client.get("/recettes/evil").content.decode()

    assert "<script>alert(1)" not in html
    assert json_ld(html)["name"] == "</script><script>alert(1)</script>"


def test_draft_recipe_page_404s_without_leaking_it(client):
    make_complete_recipe(slug="secret", title="Secret dish")

    response = client.get("/recettes/secret")

    html = response.content.decode()
    assert response.status_code == 404
    assert "Secret dish" not in html
    assert '<meta name="robots" content="noindex" />' in html


def test_admin_pages_are_noindex(client):
    response = client.get("/admin")

    assert '<meta name="robots" content="noindex" />' in response.content.decode()


def page_data(html):
    marker = '<script id="page-data" type="application/json">'
    start = html.index(marker) + len(marker)
    return json.loads(html[start : html.index("</script>", start)])


def test_recipe_page_body_has_the_recipe(client):
    recipe = published_recipe(
        slug="fondue", title="Fondue", servings="4 personnes", prep_minutes=20, cook_minutes=90, note="Servir <chaud>."
    )
    group = IngredientGroup.objects.create(recipe=recipe, name="Marinade", order=1)
    Ingredient.objects.create(group=group, prefix="Jus d'", count=Decimal("0.50"), label="citron", note="Bio")

    html = client.get("/recettes/fondue").content.decode()

    assert '<div id="root"></div>' not in html
    assert "<h1>Fondue</h1>" in html
    assert "Préparation 20 min" in html
    assert "Cuisson 1 h 30" in html
    assert "<h3>Marinade</h3>" in html
    assert '<li>Jus d&#x27;<strong>½</strong> citron<div class="note">Bio</div></li>' in html
    assert '<li id="etape-1">Mix it.</li>' in html
    assert "Servir &lt;chaud&gt;." in html


def test_home_body_links_published_recipes_only(client):
    published_recipe(slug="fondue", title="Fondue")
    published_recipe(slug="tarte", title="Tarte")
    make_complete_recipe(slug="secret", title="Secret dish")

    html = client.get("/").content.decode()

    assert 'href="/recettes/fondue"' in html
    assert 'href="/recettes/tarte"' in html
    assert "Secret dish" not in html


def test_menu_body_links_published_recipes_only(client):
    category = Category.objects.create(name="Test plats")
    MenuItem.objects.create(category=category, label="fondue", recipe=published_recipe(slug="fondue"))
    MenuItem.objects.create(category=category, label="secret", recipe=make_complete_recipe(slug="secret"))

    html = client.get("/menu").content.decode()

    assert "<h2>Test plats</h2>" in html
    assert '<a class="item linked" href="/recettes/fondue">Fondue</a>' in html
    assert '<div class="item">Secret</div>' in html


def test_page_data_matches_the_api(client):
    recipe = published_recipe(slug="fondue")
    Ingredient.objects.create(group=recipe.ingredient_groups.get(), count=Decimal("0.50"), label="citron", order=1)

    assert page_data(client.get("/recettes/fondue").content.decode()) == {
        "recipe": client.get(f"/api/recipes/{recipe.id}/").json()
    }
    assert page_data(client.get("/").content.decode()) == client.get("/api/recipes/").json()
    assert page_data(client.get("/menu").content.decode()) == client.get("/api/menu/").json()


def test_canonical_ignores_trailing_slash(client):
    published_recipe(slug="fondue")

    html = client.get("/recettes/fondue/").content.decode()

    assert '<link rel="canonical" href="https://chez.example/recettes/fondue" />' in html


def test_sitemap_lists_public_pages_only(client):
    published_recipe(slug="fondue")
    make_complete_recipe(slug="secret")

    response = client.get("/sitemap.xml")

    xml = response.content.decode()
    assert response["Content-Type"] == "application/xml"
    locations = [node.text for node in ElementTree.fromstring(xml).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert {"https://chez.example/", "https://chez.example/menu", "https://chez.example/recettes/fondue"} <= set(locations)
    assert "secret" not in xml


def test_robots_points_to_the_sitemap(client):
    response = client.get("/robots.txt")

    assert response["Content-Type"] == "text/plain"
    assert "Sitemap: https://chez.example/sitemap.xml" in response.content.decode()
