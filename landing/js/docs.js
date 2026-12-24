(function () {
  document.querySelectorAll(".docs-pre").forEach((pre) => {
    if (pre.querySelector(".docs-copy")) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "docs-copy";
    btn.textContent = "Copy";
    btn.addEventListener("click", async () => {
      const text = pre.innerText.replace(/\nCopy$/, "").trim();
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "Copied";
        setTimeout(() => {
          btn.textContent = "Copy";
        }, 1500);
      } catch {
        btn.textContent = "Copy failed";
      }
    });
    pre.appendChild(btn);
  });
})();
