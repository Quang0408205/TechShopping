/* Trang khuyến nghị */

const RECOMMENDATION_SECTIONS = [
    { key: "personal", gridId: "personalGrid", size: 16, load: loadPersonalProducts, type: "PERSONAL" },
    { key: "similar", gridId: "similarGrid", size: 4, load: loadSimilarProducts, type: "SIMILAR" },
    { key: "popular", gridId: "popularGrid", size: 4, load: loadPopularProducts },
    { key: "bundle", gridId: "bundleGrid", size: 4, load: loadBundleProducts, type: "CROSS_SELL" },
    { key: "upgrade", gridId: "upgradeGrid", size: 4, load: loadUpgradeProducts, sectionId: "upgradeSection", type: "UPSELL" }
];


document.addEventListener(
    "DOMContentLoaded",
    function () {

        const context = {
            categories: fetchCategoryMaps().catch(function () {
                return { byId: {}, bySlug: {} };
            }),
            anchor: findAnchorProductId()
        };


        RECOMMENDATION_SECTIONS.forEach(function (section) {
            renderRecommendationSection(section, context);
        });

    }
);


async function findAnchorProductId() {

    try {

        const saved = Number(localStorage.getItem(LAST_VIEWED_PRODUCT_KEY));

        if (saved > 0) {
            return saved;
        }

    } catch (error) {
        /* bỏ qua */
    }

    const popular = await fetchRecommendations("PERSONAL", null, 1, { guest: true });

    return popular.items.length ? popular.items[0].product.id : null;

}


async function renderRecommendationSection(section, context) {

    const grid = document.getElementById(section.gridId);

    if (!grid) {
        return;
    }


    if (!section.sectionId) {
        grid.innerHTML = skeletonProductGrid(section.size);
    }


    try {

        const items = await section.load(context, section.size);

        const categories = await context.categories;


        /* "Dành cho bạn" của khách chưa có hành vi và chưa trả lời bảng hỏi: mời trả lời thay cho danh sách */

        if (items.prompt) {
            grid.innerHTML = preferencePromptHtml("customer/recommendation.html");
            return;
        }

        if (items.emptyMessage) {
            grid.innerHTML = preferenceEmptyStateHtml(items);
            return;
        }


        if (section.sectionId) {

            /* Khu "nâng cấp" chỉ hiện khi thật sự có sản phẩm */

            if (items.length === 0) {
                return;
            }

            document.getElementById(section.sectionId).hidden = false;

        }


        if (items.length === 0) {
            grid.innerHTML = emptyStateHtml("Chưa có gợi ý", "Hãy xem thêm vài sản phẩm để hệ thống hiểu bạn hơn.");
            return;
        }

        renderRecommendationGrid(grid, items, categories.byId, section.type);

    } catch (error) {

        if (section.sectionId) {
            return;
        }

        const retryId = section.key + "RetryBtn";

        grid.innerHTML = errorStateHtml(getErrorMessage(error), retryId);

        document.getElementById(retryId)
            .addEventListener("click", function () {
                renderRecommendationSection(section, context);
            });

    }

}


/* ================= NGUỒN DỮ LIỆU TỪNG KHU VỰC ================= */

async function loadPersonalProducts(context, size) {

    const result = await fetchRecommendations("PERSONAL", null, size);

    if (result.source === "AI" && result.basis === "POPULAR") {
        return { prompt: true };
    }

    if (result.source === "AI" && result.basis === "PREFERENCES") {
        const note = document.getElementById("personalNote");
        document.getElementById("personalTitle").textContent = "GỢI Ý THEO SỞ THÍCH CỦA BẠN";
        note.innerHTML = preferenceNoteHtml("customer/recommendation.html");
        note.hidden = false;
        if (result.items.length === 0) {
            return {
                emptyMessage: "Không có sản phẩm nào thỏa đồng thời các yêu cầu bắt buộc. Hệ thống không tự nới lỏng điều kiện.",
                requiredConstraints: result.requiredConstraints || [],
                noMatchDiagnostics: result.noMatchDiagnostics || []
            };
        }
    }


    return result.items;

}


function preferenceEmptyStateHtml(details) {

    const backPath = "customer/recommendation.html";
    const editHref = siteUrl("customer/preferences.html?redirect=" + encodeURIComponent(backPath) +
        "#customRequirements");
    const constraints = details.requiredConstraints || [];
    const diagnostics = details.noMatchDiagnostics || [];
    let html = emptyStateHtml("Chưa có sản phẩm phù hợp", details.emptyMessage);

    if (constraints.length || diagnostics.length) {
        html += '<div class="preference-no-match" role="status">';
        if (constraints.length) {
            html += "<p><strong>Điều kiện đã áp dụng:</strong></p><ul>" +
                constraints.map(function (item) { return "<li>" + escapeHtml(item) + "</li>"; }).join("") + "</ul>";
        }
        if (diagnostics.length) {
            html += "<p><strong>Số sản phẩm còn lại sau từng điều kiện:</strong></p><ul>" +
                diagnostics.map(function (item) { return "<li>" + escapeHtml(item) + "</li>"; }).join("") + "</ul>";
        }
        html += '<a class="btn btn-dark" href="' + escapeHtml(editHref) + '">TỰ ĐIỀU CHỈNH YÊU CẦU</a></div>';
    }

    return html;

}


async function loadPopularProducts(context, size) {

    return (await fetchRecommendations("PERSONAL", null, size, { guest: true })).items;

}


async function loadAnchored(type, context, size) {

    const anchor = await context.anchor;

    return anchor ? (await fetchRecommendations(type, anchor, size)).items : [];

}


function loadSimilarProducts(context, size) {

    return loadAnchored("SIMILAR", context, size);

}


function loadBundleProducts(context, size) {

    return loadAnchored("CROSS_SELL", context, size);

}


function loadUpgradeProducts(context, size) {

    return loadAnchored("UPSELL", context, size);

}
