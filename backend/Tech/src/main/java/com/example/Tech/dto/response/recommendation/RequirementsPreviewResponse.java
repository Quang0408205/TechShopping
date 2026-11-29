package com.example.Tech.dto.response.recommendation;

import java.util.List;

public record RequirementsPreviewResponse(
        List<String> recognized,
        List<String> unrecognized,
        boolean complete
) {
}
