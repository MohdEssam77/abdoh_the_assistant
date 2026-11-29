window.setup = async () => { for (let i = 0; i < 50 && document.body.dataset.ready !== "1"; i++) await new Promise((r) => setTimeout(r, 100)); return document.body.dataset.ready; };
window.renderAt = () => {};
