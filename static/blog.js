// config.json, embedded in the page by release.py
const { headlines, links } = JSON.parse(document.getElementById("config").textContent);

const pick = (words) => words[Math.floor(Math.random() * words.length)];

document.querySelector("#headline").textContent = pick(headlines);
document.querySelector("#link").textContent = pick(links);
