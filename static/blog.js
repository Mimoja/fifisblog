// config.json, embedded in the page by release.py
const { headlines, links } = JSON.parse(document.getElementById("config").textContent);

const pick = (words) => words[Math.floor(Math.random() * words.length)];

function spin(slot) {
  const winner = pick(links);

  if (links.length < 2 || !slot.animate || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    slot.textContent = winner;
    return;
  }
  const reel = document.createElement("div");
  reel.setAttribute("aria-hidden", "true");
  const words = [winner, ...Array.from({ length: 24 }, () => pick(links)), slot.textContent];
  for (const word of words) {
    const row = document.createElement("span");
    row.textContent = word;
    reel.append(row);
  }
  slot.replaceChildren(reel);
  slot.classList.add("spinning");

  const width = (row) => `${row.getBoundingClientRect().width}px`;
  const widest = `${reel.getBoundingClientRect().width}px`;
  const distance = reel.lastChild.offsetTop - reel.firstChild.offsetTop;
  const done = () => {
    slot.classList.remove("spinning");
    slot.textContent = winner;
  };

  slot.animate(
    [{ width: widest }, { width: widest, offset: 0.8 }, { width: width(reel.firstChild) }],
    { duration: 2500, fill: "forwards" },
  );
  reel.animate(
    [{ transform: `translateY(${-distance}px)` }, { transform: "translateY(0)" }],
    { duration: 2500, easing: "cubic-bezier(0.1, 0.7, 0.2, 1)" },
  ).finished.then(done, done);
}

document.querySelector("#headline").textContent = pick(headlines);

const slot = document.querySelector(".slot");
if (slot) spin(slot);
