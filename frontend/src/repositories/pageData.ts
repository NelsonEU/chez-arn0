// API payloads the server embeds in the page (backend/content/pages.py); empty in dev
const element = document.getElementById('page-data');

export const pageData = element ? JSON.parse(element.textContent!) : {};
