# Development Guidelines

## Discord Components V2 (LayoutView)
The bot uses a custom `LayoutView` framework (Components V2) for advanced UI logic. 

**Critical Rules:**
1.  **No Message Content**: When sending a `LayoutView`, the `content` field of the message MUST be empty/null.
    *   ❌ `await interaction.response.send_message("Hello", view=my_layout_view)` -> **400 Bad Request**
    *   ✅ `await interaction.response.send_message(view=my_layout_view)`
2.  **Container Structure**: All UI elements must be inside a `Container`.
    *   Use `TextDisplay` for text.
    *   Use `Section` for grouped content.
    *   Use `ActionRow` for horizontal button grouping.
3.  **State Management**: Update the view by modifying the data and calling `update_content()`, then `edit_message(view=self)`.

## Code Style
- Use `snake_case` for variables and functions.
- Type hinting is encouraged.
