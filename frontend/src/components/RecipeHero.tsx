import { Clock, CookingPot, Globe, Users } from 'lucide-react';
import { formatMinutes } from '../formatters/duration.ts';
import type { RecipeDetail } from '../models/Recipe.ts';

export default function RecipeHero({ recipe }: { recipe: RecipeDetail }) {
  return (
    <div className="hero">
      <div className="hero-text">
        <h1>{recipe.title}</h1>
        {recipe.description ? <p className="description">{recipe.description}</p> : null}
        <div className="facts">
          {recipe.servings ? (
            <div className="fact">
              <Users size={18} aria-hidden="true" />
              {recipe.servings}
            </div>
          ) : null}
          {recipe.prepMinutes != null ? (
            <div className="fact">
              <Clock size={18} aria-hidden="true" />
              Préparation {formatMinutes(recipe.prepMinutes)}
            </div>
          ) : null}
          {recipe.cookMinutes != null ? (
            <div className="fact">
              <CookingPot size={18} aria-hidden="true" />
              Cuisson {formatMinutes(recipe.cookMinutes)}
            </div>
          ) : null}
          {recipe.cuisine ? (
            <div className="fact">
              <Globe size={18} aria-hidden="true" />
              {recipe.cuisine}
            </div>
          ) : null}
        </div>
      </div>
      {recipe.image ? (
        <img className="hero-image" src={recipe.image} alt={recipe.title} />
      ) : (
        <div className="hero-image image-placeholder">{recipe.title.charAt(0)}</div>
      )}
    </div>
  );
}
