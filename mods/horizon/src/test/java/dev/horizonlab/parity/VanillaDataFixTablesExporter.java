package dev.horizonlab.parity;

import com.google.gson.*;
import com.mojang.datafixers.DataFixUtils;
import com.mojang.datafixers.schemas.Schema;
import com.mojang.datafixers.util.Pair;
import com.mojang.serialization.Dynamic;
import com.mojang.serialization.JsonOps;
import it.unimi.dsi.fastutil.ints.Int2ObjectMap;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import net.minecraft.SharedConstants;
import net.minecraft.server.Bootstrap;
import net.minecraft.util.datafix.DataFixers;

/**
 * Original exporter of the lookup tables of the 1.13-era data fixers (DataVersion 99 to 1631), read
 * from the player's own server jar: the id mappings horizon_world::datafix needs to upgrade saves
 * made before 1.13 (datafix-tables.json, loaded by horizon-world's datafix/tables.rs).
 *
 * <p>Maps and sets are written sorted by key: every Horizon use is a lookup by key or a membership
 * test. {@code BlockStateData} is the exception, its order is the table's meaning (the first state
 * registered for a block is its default, the first legacy name registered wins), so it is read back
 * from the tables vanilla's own static initializer finished with: one line per {@code register} call,
 * in id order.
 */
public final class VanillaDataFixTablesExporter {
    private static final String FIXES = "net.minecraft.util.datafix.fixes.";
    private static final String BLOCK_STATE_DATA = FIXES + "BlockStateData";

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        var out = new JsonObject();
        pairs(out, "ITEM_FLATTENING", stringMap(FIXES + "ItemStackTheFlatteningFix", "MAP"));
        strings(out, "ITEM_DAMAGE_IDS", stringSet(FIXES + "ItemStackTheFlatteningFix", "DAMAGE_IDS"));
        var blockIds = new JsonArray();
        Map<String, Integer> blocks = cast(field(FIXES + "EntityBlockStateFix", "MAP"));
        for (var e : new TreeMap<>(nonEmpty(blocks, "MAP")).entrySet())
            blockIds.add(pair(new JsonPrimitive(e.getKey()), new JsonPrimitive(e.getValue())));
        out.add("BLOCK_IDS", blockIds);
        intPairs(out, "ITEM_IDS", intMap(FIXES + "ItemIdFix", "ITEM_NAMES"));
        strings(out, "SPECIAL_OBJECTIVE_CRITERIA", stringSet(FIXES + "StatsCounterFix", "SPECIAL_OBJECTIVE_CRITERIA"));
        strings(out, "STATS_SKIP", stringSet(FIXES + "StatsCounterFix", "SKIP"));
        pairs(out, "STATS_CUSTOM", stringMap(FIXES + "StatsCounterFix", "CUSTOM_MAP"));
        pairs(out, "STATS_ITEM_KEYS", stringMap(FIXES + "StatsCounterFix", "ITEM_KEYS"));
        pairs(out, "STATS_ENTITY_KEYS", stringMap(FIXES + "StatsCounterFix", "ENTITY_KEYS"));
        pairs(out, "STATS_ENTITIES", stringMap(FIXES + "StatsCounterFix", "ENTITIES"));
        pairs(out, "RECIPES", stringMap(FIXES + "RecipesFix", "RECIPES"));
        pairs(out, "RECIPES_RENAMENING", stringMap(FIXES + "RecipesRenameningFix", "RECIPES"));
        pairs(out, "ADVANCEMENTS", stringMap(FIXES + "AdvancementsFix", "RENAMES"));
        pairs(out, "GENERATOR_BIOMES", stringMap(FIXES + "LevelDataGeneratorOptionsFix", "MAP"));
        pairs(out, "SPAWN_EGGS", stringMap(FIXES + "ItemStackSpawnEggFix", "MAP"));
        intPairs(out, "ENCHANTMENTS", intMap(FIXES + "ItemStackEnchantmentNamesFix", "MAP"));
        pairs(out, "CORAL", stringMap(FIXES + "RenamedCoralFix", "RENAMED_IDS"));
        pairs(out, "CORAL_FANS", stringMap(FIXES + "RenamedCoralFansFix", "RENAMED_IDS"));
        pairs(out, "THE_RENAMENING_ENTITIES", stringMap(FIXES + "EntityTheRenameningFix", "RENAMED_IDS"));
        pairs(out, "THE_RENAMENING_BLOCKS", stringMap(FIXES + "EntityTheRenameningFix", "RENAMED_BLOCKS"));
        pairs(out, "COD_SALMON", stringMap(FIXES + "EntityCodSalmonFix", "RENAMED_IDS"));
        pairs(out, "COD_SALMON_EGGS", stringMap(FIXES + "EntityCodSalmonFix", "RENAMED_EGG_IDS"));
        var fixer = DataFixers.getDataFixer();
        var v1460 = schema(fixer.getSchema(DataFixUtils.makeKey(1460)), "V1460");
        var v99 = schema(fixer.getSchema(DataFixUtils.makeKey(99)), "V99");
        strings(out, "ENTITIES_V1460", new TreeSet<>(v1460.registerEntities(v1460).keySet()));
        strings(out, "ENTITIES_V99", new TreeSet<>(v99.registerEntities(v99).keySet()));
        strings(out, "BLOCK_ENTITIES_V99", new TreeSet<>(v99.registerBlockEntities(v99).keySet()));
        indexed(out, "SPAWN_EGG_ENTITIES", (String[]) field(FIXES + "ItemSpawnEggFix", "ID_TO_ENTITY"));
        pairs(out, "ENTITY_IDS", stringMap(FIXES + "EntityIdFix", "ID_MAP"));
        pairs(out, "BLOCK_ENTITY_IDS", stringMap(FIXES + "BlockEntityIdFix", "ID_MAP"));
        pairs(out, "ITEM_TO_BLOCK_ENTITY_V99", stringMap("net.minecraft.util.datafix.schemas.V99", "ITEM_TO_BLOCKENTITY"));
        indexed(out, "ITEM_POTIONS", (String[]) field(FIXES + "ItemPotionFix", "POTIONS"));
        var renames = new JsonArray();
        Map<String, Pair<String, Map<String, String>>> structures = cast(field(FIXES + "ChunkStructuresTemplateRenameFix", "RENAMES"));
        for (var e : new TreeMap<>(structures).entrySet()) {
            var templates = new JsonArray();
            for (var t : new TreeMap<>(e.getValue().getSecond()).entrySet())
                templates.add(pair(new JsonPrimitive(t.getKey()), new JsonPrimitive(t.getValue())));
            var row = pair(new JsonPrimitive(e.getKey()), new JsonPrimitive(e.getValue().getFirst()));
            row.add(templates);
            renames.add(row);
        }
        out.add("STRUCTURE_TEMPLATE_RENAMES", renames);
        var lines = new JsonArray();
        for (String line : blockStateLines()) lines.add(line);
        out.add("BLOCK_STATE_DATA", lines);
        Files.writeString(Path.of(args[0]), new GsonBuilder().disableHtmlEscaping().create().toJson(out), StandardCharsets.UTF_8);
    }

    // ------------------------------------------------------------------ BlockStateData

    /**
     * The {@code register} calls of {@code BlockStateData}'s static initializer, one tab-separated line
     * each: {@code id, name, props} of the new state, then {@code name, props} of every legacy state;
     * props are {@code key=value} joined by {@code ;}, sorted by key, empty when there are none.
     *
     * <p>{@code register} is private and only the static initializer calls it, so the calls are read
     * back from the tables it left behind: {@code MAP} holds the state of every id, {@code ID_BY_OLD}
     * every legacy state with the id it maps to, and {@code BLOCK_DEFAULTS} the state
     * {@code finalizeMaps} fills an id with that never had a call of its own. An id is its own call
     * when a legacy state names it or when its state is not its block's default; an id vanilla merely
     * defaulted gets no line, exactly like a call the initializer never made.
     */
    private static List<String> blockStateLines() throws Exception {
        var type = Class.forName(BLOCK_STATE_DATA);
        var map = (Dynamic<?>[]) field(type, "MAP");
        var defaults = (Dynamic<?>[]) field(type, "BLOCK_DEFAULTS");
        Object2IntMap<Dynamic<?>> byOld = cast(field(type, "ID_BY_OLD"));
        Object2IntMap<String> byName = cast(field(type, "ID_BY_OLD_NAME"));
        var legacy = new TreeMap<Integer, List<Dynamic<?>>>();
        for (var entry : byOld.object2IntEntrySet())
            legacy.computeIfAbsent(entry.getIntValue(), id -> new ArrayList<>()).add(entry.getKey());
        var ids = new ArrayList<Integer>(legacy.size());
        var calls = new ArrayList<Dynamic<?>[]>(legacy.size());
        for (int id = 0; id < map.length; id++) {
            var old = legacy.get(id);
            if (old == null && (map[id] == null || map[id] == defaults[id >> 4])) continue;
            var all = new Dynamic<?>[old == null ? 1 : old.size() + 1];
            all[0] = map[id];
            if (old != null) for (int i = 0; i < old.size(); i++) all[i + 1] = old.get(i);
            ids.add(id);
            calls.add(all);
        }
        checkReplay(ids, calls, map, byName);
        var lines = new ArrayList<String>(calls.size());
        for (int i = 0; i < calls.size(); i++) {
            var call = calls.get(i);
            var line = new StringBuilder().append(ids.get(i)).append(fragment(call[0]));
            // Every legacy state of a line maps to that line's id, so their order is not part of the
            // table: sorted, the file is the same on every run and for every game version.
            var old = new TreeSet<String>();
            for (int j = 1; j < call.length; j++) old.add(fragment(call[j]));
            for (var state : old) line.append(state);
            lines.add(line.toString());
        }
        return lines;
    }

    /** One state as {@code \t name \t props}; props are {@code key=value} joined by {@code ;}, sorted by key. */
    private static String fragment(Dynamic<?> state) {
        var json = state.convert(JsonOps.INSTANCE).getValue().getAsJsonObject();
        var keys = new TreeSet<>(json.keySet());
        if (!keys.contains("Name") || !Set.of("Name", "Properties").containsAll(keys))
            throw new IllegalStateException("unexpected state " + json);
        var line = new StringBuilder().append('\t').append(json.get("Name").getAsString()).append('\t');
        if (json.has("Properties")) {
            var props = new TreeMap<String, String>();
            for (var p : json.getAsJsonObject("Properties").entrySet()) props.put(p.getKey(), p.getValue().getAsString());
            var joined = new StringJoiner(";");
            props.forEach((k, v) -> joined.add(k + "=" + v));
            line.append(joined);
        }
        return line.toString();
    }

    /**
     * The lines replayed as horizon-world's block_state_data.rs reads them give vanilla's own finished
     * tables: the state of every id (by identity) and the id of every legacy name.
     */
    private static void checkReplay(List<Integer> ids, List<Dynamic<?>[]> calls, Dynamic<?>[] map,
            Object2IntMap<String> byName) {
        var replay = new Dynamic<?>[map.length];
        var defaults = new Dynamic<?>[map.length >> 4];
        var names = new HashMap<String, Integer>();
        for (int i = 0; i < ids.size(); i++) {
            int id = ids.get(i);
            var call = calls.get(i);
            if (replay[id] != null) throw new IllegalStateException("BlockStateData id " + id + " has two lines");
            replay[id] = call[0];
            if (defaults[id >> 4] == null) defaults[id >> 4] = call[0];
            for (int j = 1; j < call.length; j++) names.putIfAbsent(call[j].get("Name").asString(""), id);
        }
        for (int i = 0; i < replay.length; i++) {
            if (replay[i] == null) replay[i] = defaults[i >> 4];
            if (replay[i] != map[i]) throw new IllegalStateException("BlockStateData replay differs at id " + i);
        }
        if (!names.equals(new HashMap<>(byName))) throw new IllegalStateException("BlockStateData replay differs in ID_BY_OLD_NAME");
    }

    // ------------------------------------------------------------------ fields

    private static Object field(String className, String name) throws Exception {
        return field(Class.forName(className), name);
    }

    private static Object field(Class<?> type, String name) throws Exception {
        Field f = type.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(null);
    }

    @SuppressWarnings("unchecked")
    private static <T> T cast(Object o) {
        return (T) o;
    }

    private static Schema schema(Schema schema, String simpleName) {
        if (!schema.getClass().getSimpleName().equals(simpleName))
            throw new IllegalStateException("expected schema " + simpleName + ", got " + schema.getClass().getName());
        return schema;
    }

    private static Map<String, String> stringMap(String className, String name) throws Exception {
        return new TreeMap<>(VanillaDataFixTablesExporter.<Map<String, String>>nonEmpty(cast(field(className, name)), name));
    }

    private static Set<String> stringSet(String className, String name) throws Exception {
        return new TreeSet<>(VanillaDataFixTablesExporter.<Set<String>>nonEmpty(cast(field(className, name)), name));
    }

    private static Map<Integer, String> intMap(String className, String name) throws Exception {
        Int2ObjectMap<String> map = cast(field(className, name));
        return new TreeMap<>(nonEmpty(map, name));
    }

    // ------------------------------------------------------------------ JSON

    private static JsonArray pair(JsonElement a, JsonElement b) {
        var p = new JsonArray();
        p.add(a);
        p.add(b);
        return p;
    }

    private static void pairs(JsonObject out, String name, Map<String, String> map) {
        var a = new JsonArray();
        map.forEach((k, v) -> a.add(pair(new JsonPrimitive(k), new JsonPrimitive(v))));
        out.add(name, a);
    }

    private static void intPairs(JsonObject out, String name, Map<Integer, String> map) {
        var a = new JsonArray();
        map.forEach((k, v) -> a.add(pair(new JsonPrimitive(k), new JsonPrimitive(v))));
        out.add(name, a);
    }

    private static void strings(JsonObject out, String name, Set<String> set) {
        if (set.isEmpty()) throw new IllegalStateException(name + " is empty");
        var a = new JsonArray();
        set.forEach(a::add);
        out.add(name, a);
    }

    /** The non-null entries of an array indexed by a legacy damage value. */
    private static void indexed(JsonObject out, String name, String[] values) {
        var map = new TreeMap<Integer, String>();
        for (int i = 0; i < values.length; i++) if (values[i] != null) map.put(i, values[i]);
        intPairs(out, name, nonEmpty(map, name));
    }

    private static <T> T nonEmpty(T value, String name) {
        boolean empty = value instanceof Map<?, ?> m ? m.isEmpty() : value instanceof Collection<?> c && c.isEmpty();
        if (value == null || empty) throw new IllegalStateException(name + " is empty");
        return value;
    }
}
