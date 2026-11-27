const statusNodes = Array.from(document.querySelectorAll("[data-resume-status-id]"));

async function refreshResumeStatuses() {
    const stillProcessing = statusNodes.some((node) =>
        ["queued", "pending", "processing"].includes(node.dataset.status)
    );

    if (!stillProcessing) {
        return;
    }

    try {
        const response = await fetch("/resume/status", {
            credentials: "same-origin",
            cache: "no-store",
            headers: { Accept: "application/json" },
        });

        if (response.ok) {
            const result = await response.json();
            for (const resume of result.resumes) {
                const statusNode = statusNodes.find(
                    (node) => node.dataset.resumeStatusId === String(resume.id),
                );
                if (statusNode) {
                    statusNode.dataset.status = resume.status;
                    statusNode.textContent = resume.message;
                }
            }
        }
    } catch {
        // Keep the last safe status visible and retry while work is pending.
    }

    window.setTimeout(refreshResumeStatuses, 2000);
}

window.setTimeout(refreshResumeStatuses, 1200);
