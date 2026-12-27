"""Serves the SPA's index.html with per-page share tags and content, since crawlers may not run JS."""

import json
from decimal import Decimal

from django.conf import settings
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils.html import json_script
from django.utils.safestring import mark_safe
from rest_framework.utils.encoders import JSONEncoder

from .models import Category, Recipe
from .serializers import CategorySerializer, RecipeDetailSerializer, RecipeListSerializer

SITE_NAME = "Chez Arnaud"
SITE_DESCRIPTION = "Les recettes et la carte de la maison d'Arnaud."
DEFAULT_IMAGE = "/images/me_cook.png"
AUTHOR = "Arnaud Etienne"
EMPTY_ROOT = '<div id="root"></div>'

# Mirrors frontend/src/formatters/ingredient.ts
FRACTIONS = {Decimal("0.25"): "¼", Decimal("0.5"): "½", Decimal("0.75"): "¾"}


def absolute_url(request, path):
    return settings.SITE_URL + path if settings.SITE_URL else request.build_absolute_uri(path)


def format_count(count):
    if count is None:
        return ""
    return FRACTIONS.get(count) or format(count.normalize(), "f")


def format_quantity(item):
    return " ".join(filter(None, [format_count(item.count), item.unit]))


def format_ingredient_line(item):
    base = item.prefix + " ".join(filter(None, [format_quantity(item), item.label]))
    return f"{base} — {item.note}" if item.note else base


# Mirrors frontend/src/formatters/duration.ts
def format_minutes(minutes):
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest:02}" if rest else f"{hours} h"


def iso_duration(minutes):
    return f"PT{minutes}M"


def recipe_json_ld(request, recipe):
    """schema.org Recipe: https://developers.google.com/search/docs/appearance/structured-data/recipe"""
    page_url = absolute_url(request, f"/recettes/{recipe.slug}")
    data = {
        "@context": "https://schema.org/",
        "@type": "Recipe",
        "name": recipe.title,
        "url": page_url,
        "author": {"@type": "Person", "name": AUTHOR},
        "datePublished": recipe.published_at.date().isoformat(),
        "recipeIngredient": [
            format_ingredient_line(item) for group in recipe.ingredient_groups.all() for item in group.items.all()
        ],
        "recipeInstructions": [
            {"@type": "HowToStep", "text": step.text, "url": f"{page_url}#etape-{n}"}
            for n, step in enumerate(recipe.steps.all(), 1)
        ],
    }
    if recipe.image:
        data["image"] = [absolute_url(request, recipe.image.url)]
    if recipe.description:
        data["description"] = recipe.description
    if recipe.servings:
        data["recipeYield"] = recipe.servings
    if recipe.cuisine:
        data["recipeCuisine"] = recipe.cuisine
    if recipe.prep_minutes is not None:
        data["prepTime"] = iso_duration(recipe.prep_minutes)
    if recipe.cook_minutes is not None:
        data["cookTime"] = iso_duration(recipe.cook_minutes)
    if recipe.prep_minutes is not None or recipe.cook_minutes is not None:
        data["totalTime"] = iso_duration((recipe.prep_minutes or 0) + (recipe.cook_minutes or 0))
    # Escape like Django's json_script so recipe text can't close the <script> tag
    text = json.dumps(data, ensure_ascii=False)
    return mark_safe(text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def recipe_facts(recipe):
    facts = [recipe.servings]
    if recipe.prep_minutes is not None:
        facts.append(f"Préparation {format_minutes(recipe.prep_minutes)}")
    if recipe.cook_minutes is not None:
        facts.append(f"Cuisson {format_minutes(recipe.cook_minutes)}")
    facts.append(recipe.cuisine)
    return [fact for fact in facts if fact]


def recipe_ingredients(recipe):
    return [
        {
            "name": group.name,
            "items": [
                {"prefix": item.prefix, "quantity": format_quantity(item), "label": item.label, "note": item.note}
                for item in group.items.all()
            ],
        }
        for group in recipe.ingredient_groups.all()
    ]


def page_meta(request, path):
    """(meta, status) for a URL path; meta keys feed content/head.html and the page's body_template."""
    meta = {"title": SITE_NAME, "description": SITE_DESCRIPTION, "image": DEFAULT_IMAGE, "type": "website"}

    if path == "/":
        recipes = RecipeListSerializer(Recipe.objects.filter(published_at__isnull=False), many=True).data
        meta.update(
            title=f"{SITE_NAME} — Recettes", body_template="content/recipes.html", page_data={"recipes": recipes}
        )
    elif path.rstrip("/") == "/menu":
        categories = CategorySerializer(Category.objects.prefetch_related("items__recipe"), many=True).data
        meta.update(
            title=f"{SITE_NAME} — Menu", body_template="content/menu.html", page_data={"categories": categories}
        )
    elif path.startswith("/recettes/"):
        slug = path.removeprefix("/recettes/").strip("/")
        recipe = (
            Recipe.objects.filter(slug=slug, published_at__isnull=False)
            .prefetch_related("ingredient_groups__items", "steps")
            .first()
        )
        if not recipe:
            return {**meta, "title": f"{SITE_NAME} — Recette", "noindex": True}, 404
        meta.update(
            title=f"{SITE_NAME} — {recipe.title}",
            type="article",
            json_ld=recipe_json_ld(request, recipe),
            body_template="content/recipe.html",
            recipe=recipe,
            facts=recipe_facts(recipe),
            ingredients=recipe_ingredients(recipe),
            page_data={"recipe": RecipeDetailSerializer(recipe).data},
        )
        if recipe.description:
            meta["description"] = recipe.description
        if recipe.image:
            meta["image"] = recipe.image.url
    elif path.startswith("/admin"):
        meta["noindex"] = True

    return meta, 200


def spa(request):
    meta, status = page_meta(request, request.path)
    meta.update(
        url=absolute_url(request, request.path.rstrip("/") or "/"),
        image=absolute_url(request, meta["image"]),
        site_name=SITE_NAME,
    )
    head = render_to_string("content/head.html", meta)
    html = (settings.FRONTEND_DIST / "index.html").read_text()
    html = html.replace("</head>", head + "</head>", 1)
    if "body_template" in meta:
        body = render_to_string(meta["body_template"], meta)
        # Lets React's first render show the same content without waiting for the API
        data = json_script(meta["page_data"], "page-data", encoder=JSONEncoder)
        html = html.replace(EMPTY_ROOT, f'<div id="root">{body}</div>\n{data}', 1)
    return HttpResponse(html, status=status)


def sitemap(request):
    slugs = Recipe.objects.filter(published_at__isnull=False).values_list("slug", flat=True)
    paths = ["/", "/menu", *(f"/recettes/{slug}" for slug in slugs)]
    urls = [absolute_url(request, path) for path in paths]
    return HttpResponse(render_to_string("content/sitemap.xml", {"urls": urls}), content_type="application/xml")


def robots(request):
    # /admin isn't disallowed: crawlers must reach it to see its noindex tag
    lines = ["User-agent: *", "Disallow:", "", f"Sitemap: {absolute_url(request, '/sitemap.xml')}", ""]
    return HttpResponse("\n".join(lines), content_type="text/plain")
