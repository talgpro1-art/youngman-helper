// A Streamlit rerun can replace rows, including the ones added by 더 보기.
// Delegate to one listener set, and never send option clicks back to Python.
(() => {
  const root = document.querySelector(".st-key-sales_rows");
  if (!root || root.dataset.controlsReady) return;
  root.dataset.controlsReady = "true";

  function fallbackThumbnail(image) {
    if (!image.matches("img.vehicle-thumb") || !image.complete || image.naturalWidth) return;
    const placeholder = document.createElement("div");
    placeholder.className = "car-placeholder";
    placeholder.textContent = "사진 없음";
    image.replaceWith(placeholder);
  }
  root.addEventListener("error", event => {
    if (event.target instanceof HTMLImageElement) fallbackThumbnail(event.target);
  }, true);
  root.querySelectorAll("img.vehicle-thumb").forEach(fallbackThumbnail);
  const railSelector = ".consult-rail";

  function refreshArrows(rail) {
    const controls = rail.parentElement.querySelector(".rail-controls");
    const end = rail.scrollWidth - rail.clientWidth;
    controls.querySelector('[data-move="-1"]').disabled = rail.scrollLeft <= 1;
    controls.querySelector('[data-move="1"]').disabled = rail.scrollLeft >= end - 1;
  }

  function move(rail, direction) {
    const step = rail.children[1].offsetLeft - rail.children[0].offsetLeft;
    const max = rail.scrollWidth - rail.clientWidth;
    // At the right edge the final snap point may be a fraction of a card.
    const index = direction > 0 ? Math.floor((rail.scrollLeft + 1) / step) + 1
                                : Math.ceil((rail.scrollLeft - 1) / step) - 1;
    rail.scrollTo({left: Math.min(max, index * step)});
  }

  function setOpen(button, open) {
    const panel = button.closest(".vehicle-card").querySelector(".consult-panel");
    button.setAttribute("aria-expanded", String(open));
    panel.hidden = !open;
    const rail = panel.querySelector(railSelector);
    if (open && rail) {
      rail.scrollTo({left: 0, behavior: "instant"});
      refreshArrows(rail);
    }
  }

  function toggle(button) {
    const former = root.querySelector('.option-trigger[aria-expanded="true"]');
    const position = button.getBoundingClientRect().top;
    if (former) setOpen(former, false);
    if (button === former) return;
    setOpen(button, true);

    // Closing a panel higher in the list must not displace the tapped row.
    const scroller = root.closest('[data-testid="stMain"]');
    if (former && scroller) {
      scroller.scrollTop += button.getBoundingClientRect().top - position;
    }
    const panel = button.closest(".vehicle-card").querySelector(".consult-panel");
    const overflow = panel.getBoundingClientRect().bottom - window.innerHeight + 12;
    const room = button.getBoundingClientRect().top - 76;
    if (scroller && overflow > 0 && room > 0) {
      scroller.scrollBy({top: Math.min(overflow, room), behavior: "instant"});
    }
  }

  // After a filter change React can reuse the same article for a different
  // rank. Do not transfer a disclosure (including the document audit) to it.
  new MutationObserver(changes => {
    for (const {target} of changes) {
      if (!target.matches(".option-trigger")) continue;
      setOpen(target, false);
      target.closest(".vehicle-card").querySelector(".document-check").open = false;
    }
  }).observe(root, {subtree: true, attributeFilter: ["aria-controls"]});

  root.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button?.matches(".option-trigger")) toggle(button);
    if (button?.matches(".rail-controls button")) {
      move(button.closest(".consult-panel").querySelector(railSelector), Number(button.dataset.move));
    }
  });

  root.addEventListener("keydown", event => {
    const rail = event.target.closest(railSelector);
    if (event.key === "Escape" && event.target.closest(".consult-panel")) {
      const button = event.target.closest(".vehicle-card").querySelector(".option-trigger");
      toggle(button);
      button.focus({preventScroll: true});
    } else if (rail && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      if (event.key === "Home" || event.key === "End") {
        rail.scrollTo({left: event.key === "Home" ? 0 : rail.scrollWidth});
      } else {
        move(rail, event.key === "ArrowRight" ? 1 : -1);
      }
    }
  });

  root.addEventListener("scroll", event => {
    if (event.target.matches(railSelector)) refreshArrows(event.target);
  }, true);

  new ResizeObserver(() => {
    const rail = root.querySelector(".consult-panel:not([hidden]) .consult-rail");
    if (rail) refreshArrows(rail);
  }).observe(root);
})();
