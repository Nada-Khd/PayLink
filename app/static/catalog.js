(async function loadCatalog() {
  const target = document.getElementById("catalog");
  try {
    const response = await fetch("/api/catalog");
    if (!response.ok) throw new Error("Could not load the catalog.");
    const data = await response.json();
    target.replaceChildren();

    if (!data.billers || data.billers.length === 0) {
      target.textContent = "No active biller services are available.";
      return;
    }

    data.billers.forEach((service) => {
      const card = document.createElement("section");
      card.className = "service";

      const title = document.createElement("h2");
      title.textContent = `${service.biller_name} - ${service.service_name}`;

      const details = document.createElement("p");
      details.textContent =
        `Allowed bill amount: ${service.min_amount} to ${service.max_amount} EGP`;

      const fieldsTitle = document.createElement("strong");
      fieldsTitle.textContent = "Required customer information:";

      const fields = document.createElement("ul");
      (service.input_fields || []).forEach((field) => {
        const item = document.createElement("li");
        item.textContent = `${field.label}${field.is_required ? " (required)" : " (optional)"}`;
        fields.appendChild(item);
      });

      card.append(title, details, fieldsTitle, fields);
      target.appendChild(card);
    });
  } catch (error) {
    target.textContent = error.message || "Catalog is temporarily unavailable.";
  }
})();
