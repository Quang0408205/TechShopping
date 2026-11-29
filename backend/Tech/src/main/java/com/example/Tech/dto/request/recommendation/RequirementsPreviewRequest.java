package com.example.Tech.dto.request.recommendation;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record RequirementsPreviewRequest(

        @NotBlank(message = "Enter a requirement to analyze")
        @Size(max = 500, message = "Custom requirements must be at most 500 characters")
        String customRequirements
) {
}
