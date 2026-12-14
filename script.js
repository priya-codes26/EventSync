// EventSync Dashboard

function updateDashboard() {
    fetch("/api/attendance")
        .then(response => response.json())
        .then(data => {
            const total = document.getElementById("total");
            const checked = document.getElementById("checked");
            const remaining = document.getElementById("remaining");

            if (total) total.textContent = data.total;
            if (checked) checked.textContent = data.checked;
            if (remaining) remaining.textContent = data.remaining;
        })
        .catch(error => console.log("Dashboard update error:", error));
}

setInterval(updateDashboard, 5000);