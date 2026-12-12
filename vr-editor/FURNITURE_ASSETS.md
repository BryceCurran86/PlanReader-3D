# Presentation furniture
The build bundles six locally cached 1k glTF assets from [Poly Haven](https://polyhaven.com/models/furniture) under [CC0-1.0](https://polyhaven.com/license). The build script verifies provider MD5, size, allowed local dependencies and locally cached SHA-256. No runtime external API calls.

- dining_chair_02 ? https://polyhaven.com/a/dining_chair_02
- dining_table ? https://polyhaven.com/a/dining_table
- coffee_table_round_01 ? https://polyhaven.com/a/coffee_table_round_01
- sofa_03 ? https://polyhaven.com/a/sofa_03

Only corresponding default catalogue entries are substituted; semantic fixture envelope and all editing/costing identity are retained. If unavailable, the existing editable mesh is retained. No source fixture or brand specification is inferred.

- modern_arm_chair_01 ? https://polyhaven.com/a/modern_arm_chair_01
- painted_wooden_nightstand ? https://polyhaven.com/a/painted_wooden_nightstand

## Texture and geometry preparation
The asset build prepares mipmapped KTX2 UASTC textures at the original resolution (including 512px plank atlases), with sRGB for albedo and linear for normal/roughness/ARM data. Source JPEGs and glTF remain for fallback. Three KTX2Loader transcodes to the renderer-supported GPU format; its workers and WASM are served locally. HDR environment, live irradiance, reflection and generated procedural/editing textures are intentionally separate and not encoded as LDR Basis textures. This is GPU storage compression, not a claim that UASTC files are smaller than source JPEGs on the network.

The pinned meshoptimizer simplifier generates a shared alternative index buffer, preserving vertex attributes, seams, original pick geometry and semantic objects. Balanced/performance select it only at bounded distance/angular error with hysteresis; high quality keeps full detail. New armchair and bedside table models are illustrative fixed visual assets, not manufacturer specifications.
