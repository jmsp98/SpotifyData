# Coding Principles

## Why use Object-Oriented Programming?

Object-oriented programming (OOP) in Python is used so that code is organised around objects that combine data and behaviour. This makes complex data analysis pipelines easier to reason about, re-use, extend, and test, especially when many related concepts share structure but differ in details.

**OOP is most useful when:**
- The domain naturally has entities with state and behaviour (e.g. analysers, aggregators, time-based processors, loaders).
- There is a need for shared logic with small variations (artist vs song aggregations, daily vs monthly patterns, different listening metrics).
- Functionality must be unit testable in isolation.

Classes should encapsulate a coherent responsibility (single-responsibility principle), not be "god objects" holding everything.

---

## Best Practices

### 1. File, Class, and Feature Structure

- Avoid expanding the scope of what a file or class is responsible for; create new files and classes for new functionality.
- Features should be injected into the pipeline so that code there is limited to expressing, at a high level, how the feature changes/affects the analysis.
- Keep classes focused on a single responsibility rather than becoming "god objects".

### 2. Method / Function Structure

#### Naming

Internal methods (not called outside the class) should be prefixed with an underscore, e.g. `_calculate_something`.

**Names should:**
- Start with a verb that captures the general action — e.g. `get`, `make`, `fetch`, `calculate`, `check`, `find`, `set`.
- Be plain English, not a random collection of keywords or opaque acronyms.
- Be as long as needed to communicate what the method does, but avoid low-level implementation details.
- Capture the objective functionality of the method:
  - Not overly specific to a single current usage so the method name still makes sense if reused elsewhere.
  - Not so general that it could make sense in contexts where the method should not be used.

A reader should be able to understand the higher-level method without needing to click into every lower-level helper it calls.

#### Docstrings and Type Hints

All methods should use type hints for parameters and return values:
- If nothing is returned, specify `-> None`.
- For composite types, give inner types, e.g. `list[str]`, `dict[str, float]`.
- For multiple return values, type as a tuple, e.g. `-> tuple[str, list[float]]`.

Every public method and important internal method should have a docstring that:
- Explains the key details of what the method does (not just restating the name).
- Documents parameters with `:param <name>: ...` including type/shape/units where relevant.
- Describes the return value with `:return: ...` including type/shape/units and conventions (e.g. sign of an imbalance).
- Docstrings must be kept in sync with the actual signature and implementation (no stale parameter names or options).

### 3. Attributes, Encapsulation, and State

- Keep the number of instance attributes small and logically grouped.
- Distinguish clearly between:
  - **Public API**: attributes and methods intended for use by other code.
  - **Internal details**: attributes and methods that may change without warning.

**Visibility conventions:**
- Public: `attribute`, `method()`.
- Internal by convention: `_attribute`, `_method()`.
- Strictly private (rare): `__attribute`, `__method()`.

Methods should have clear, predictable effects on state:
- Avoid "action at a distance", where external code directly mutates internal attributes.
- Prefer:
  - Methods that return new values without mutating state, or
  - Methods that mutate state in a single, obvious place with clear invariants.

### 4. Inheritance, Composition, and Injectability

#### Inheritance vs Composition

- Use inheritance sparingly to model genuine "is-a" relationships.
- Subclasses may override behaviour, but:
  - Avoid deep or wide hierarchies.
  - Overriding should not make control flow opaque.
  - Use `super()` in overridden methods (especially `__init__`) to ensure base-class initialisation.
- Prefer composition where possible:
  - Use "has-a" relationships (e.g. a method class that has access to key dataframes).
  - Delegate work to contained objects to keep interfaces small and focused.

#### Injectability

- New features should be injected into the pipeline, not entangled with the core analysis methodology.
- For new features:
  - Injection at a few clear, high-level call sites (e.g. a single line calling a high-level method).
  - Method names should contain the feature name to make search easy, but should not encode toggle logic in the name (avoid names like `_calculate_metric_if_enabled`).
  - Toggling should happen inside the feature methods, typically:
    ```python
    if self.config.feature_enabled:
        ...
    ```
    ensuring only that line runs when the feature is disabled.
- When adding a feature, prefer adjusting how existing core dataframes are set up, rather than how they are used.
- Keep usage of shared data structures consistent to avoid tangled dependencies between features.

### 5. Interfaces, Layout, and Cohesion

#### Small, Clear Interfaces

- Limit the number of public methods and attributes per class.
- Keep the surface area as small as practical to:
  - Make classes easier to understand.
  - Reduce dependencies for testing and reuse.

#### High Cohesion

- Methods and attributes on a class should belong together conceptually.
- If a class accumulates unrelated behaviours, split it into smaller classes.

#### Method Layout

Within a method, keep code at a single conceptual level:
- High-level orchestration in one place.
- Low-level details pushed down into helper methods.
- Extract low-level details into well-named helpers even if they are simple; this:
  - Improves readability (easier to scan the high-level logic).
  - Provides a clear place to add future checks or extra behaviour.

### 6. Properties and Access Patterns

- Use `@property` where a value is conceptually an attribute but needs:
  - Computed logic,
  - Validation,
  - Or caching.
- Read-only properties can enforce invariants; use setters (`@x.setter`) where controlled mutation is needed.
- Properties are also useful to keep backward compatibility when refactoring an attribute into computed logic.

### 7. Testability and Unit Tests

> There is currently no test suite; a comprehensive one is planned. These rules apply to it once added.

Design methods to be small and single-purpose, which:
- Makes them easier to read and reason about.
- Increases the ease and coverage of unit tests, especially for edge cases.

Public methods should orchestrate behaviour; private helpers can be unit-tested where they add value.

**Unit testing rules:**

#### Minimal Inputs, Maximum Coverage
- Use the smallest input set that still covers intended functionality.

#### Tests Reflect Output Changes
- If a code change alters outputs, relevant tests should fail; if outputs don't change, tests should continue to pass.

#### Preserve Existing Functionality
- Avoid breaking tests unnecessarily; existing tests capture expected behaviour of the model.

#### Mocking Strategy
- Don't mock the component under test. It is fine to patch/mask unrelated dependencies, but keep the tested unit as close as possible to its in-model behaviour.

#### Refactor for Testability
- If a method is hard to test thoroughly, break it into smaller, focused parts.

### 8. Style, Typing, and Tooling

- Use consistent naming, formatting, and import style
- Add type hints throughout:
  - Improves readability of APIs.
  - Enables static analysis tools (e.g. mypy).
- Use `black` (enforced via pre-commit) to enforce consistency.
- Ensure OOP-heavy modules are covered by automated tests; design class APIs with testing in mind (minimal dependencies, injectable collaborators instead of hard-coded globals).

### 9. Configurability and Designed Extension Points

**Key configuration artefacts:**
- Raw data inputs: Spotify JSON exports in `data/raw/SpotifyExtendedStreamingHistory/`.
- Constants: thresholds and parameters in `src/pipeline/constants.py`.

**Designed points of configurability:**
- Different aggregation methods should share as much code as possible, differing mainly in grouping or time periods.
- Implementations should use child classes with specific methods; tests should follow the same steps as in the analysis pipeline.

---

## Exercises

### What are the benefits of making a method for a single line of code, rather than writing the code out explicitly?

1. **Readability**
   - With a good name, you can understand the intent from the call site without reading the expression.
   - This matches the Code Structure Rules goal that higher‑level methods should be readable without drilling into all details.

2. **Documentation**
   - The method gives you a place for a docstring and type hints. This tells you exactly what the variables are, their types/units, and how the value is defined.

3. **Ease of testing**
   - A one‑line method can still have edge cases; putting it in a method makes it trivial to unit‑test in isolation, per the "Minimal inputs, maximum coverage" rule.

4. **Shared code / single source of truth**
   - If that one‑liner is needed in multiple places, you call the method instead of duplicating the expression.
   - This means:
     - Fixing a bug once fixes it everywhere.
     - Extending the behaviour for a new feature happens in one place.
     - Future contributors do not "make up" a slightly different version and get it wrong.

5. **Scalability / future changes**
   - Even if it is one line now, there is a clear, named hook to grow if the logic needs extra checks or branches later, in line with the emphasis on scalability and feature injectability.

### Is the following bad practice?

> "Some songs might have incorrect duration metadata in the Spotify data. Therefore, a new input could be implemented, listing a series of suspected tracks, such that the analysis can adjust their durations by 10%"

**Why push back on this change?**

1. **It adds a second way to do something we can already do:**
   - You can already correct song durations by editing the raw data or adding a pre-processing step.
   - Adding an analysis-side "+10% for these track IDs" path is just duplicating functionality.

2. **It bloats the pipeline interface:**
   - New inputs are long‑term tech debt: they must be documented, taught to new joiners, wired into tooling, regression tests, QA, etc.
   - Analysis inputs should be data for the pipeline, not a place to encode commentary about data quality ("suspected tracks") or data cleaning workflow.

**If this becomes a popular request, how should it be dealt with?**

Build a separate tool (outside the analysis pipeline) that:
- Takes a list of track IDs + corrections.
- Updates the underlying data files accordingly.

**Why this fits the guidance:**
- Tools are easier to evolve and maintain than extra pipeline inputs.
- The pipeline still sees a single, consistent input format (just clean data), keeping the core code simple and testable.
- Users get the workflow they want, but the complexity lives in a dedicated pre‑processing tool, not inside the core analysis pipeline.

---

## Summary

These principles prioritize:
- **Clarity** over cleverness
- **Testability** over convenience
- **Single responsibility** over monolithic classes
- **Composition** over inheritance
- **Small interfaces** over feature-rich APIs
- **Explicit intent** through naming and documentation
- **Simplicity** through well-factored helper methods
