package io.github.sumikof.graphrag.soot;

import soot.PackManager;
import soot.Scene;
import soot.SootMethod;
import soot.jimple.toolkits.callgraph.CallGraph;
import soot.options.Options;

import java.util.ArrayList;
import java.util.List;

public final class SootRunner {

    public List<CallGraphEdge> run(
        String classpath,
        List<String> entrypointClasses,
        String cgAlgorithm
    ) {
        Options.v().set_soot_classpath(classpath);
        Options.v().set_whole_program(true);
        Options.v().set_allow_phantom_refs(true);
        Options.v().set_prepend_classpath(true);
        Options.v().set_no_bodies_for_excluded(true);
        Options.v().setPhaseOption("cg", "enabled:true");

        switch (cgAlgorithm) {
            case "cha" -> {
                Options.v().setPhaseOption("cg.cha", "enabled:true");
                Options.v().setPhaseOption("cg.spark", "enabled:false");
            }
            case "spark" -> {
                Options.v().setPhaseOption("cg.cha", "enabled:false");
                Options.v().setPhaseOption("cg.spark", "enabled:true");
            }
            default -> throw new IllegalArgumentException(
                "Unknown algorithm: " + cgAlgorithm);
        }

        // Resolve entry-point classes BEFORE loadNecessaryClasses(). Once
        // loadNecessaryClasses() runs, Soot's Scene is fixed and subsequent
        // loadClassAndSupport() calls inside EntryPointResolver throw.
        List<SootMethod> eps = new EntryPointResolver().resolve(entrypointClasses);
        if (!eps.isEmpty()) {
            Scene.v().setEntryPoints(eps);
        }

        Scene.v().loadNecessaryClasses();

        PackManager.v().runPacks();
        CallGraph cg = Scene.v().getCallGraph();

        List<CallGraphEdge> edges = new ArrayList<>();
        for (soot.jimple.toolkits.callgraph.Edge e : cg) {
            SootMethod src = e.src();
            SootMethod tgt = e.tgt();
            if (src == null || tgt == null) continue;
            edges.add(new CallGraphEdge(src.getSignature(), tgt.getSignature()));
        }
        return edges;
    }
}
