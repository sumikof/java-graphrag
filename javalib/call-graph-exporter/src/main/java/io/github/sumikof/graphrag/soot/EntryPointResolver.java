package io.github.sumikof.graphrag.soot;

import soot.Scene;
import soot.SootClass;
import soot.SootMethod;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.logging.Logger;

public final class EntryPointResolver {

    private static final Logger LOG = Logger.getLogger(EntryPointResolver.class.getName());

    public List<SootMethod> resolve(List<String> classNames) {
        List<SootMethod> result = new ArrayList<>();
        for (String name : classNames) {
            SootClass klass;
            try {
                klass = Scene.v().loadClassAndSupport(name);
                klass.setApplicationClass();
            } catch (Exception e) {
                LOG.warning("Class not found, skipping: " + name);
                continue;
            }

            Optional<SootMethod> main = findMain(klass);
            if (main.isPresent()) {
                result.add(main.get());
                LOG.info("Entry point (main): " + main.get().getSignature());
                continue;
            }

            List<SootMethod> publics = klass.getMethods().stream()
                .filter(SootMethod::isPublic)
                .filter(m -> !isConstructorOrInitializer(m))
                .toList();

            if (publics.isEmpty()) {
                LOG.warning("No public methods found on " + name);
            } else {
                result.addAll(publics);
                LOG.info("Entry points (public x" + publics.size() + "): " + name);
            }
        }
        if (!classNames.isEmpty() && result.isEmpty()) {
            throw new IllegalStateException(
                "No entry points could be resolved from the specified classes");
        }
        return result;
    }

    private static Optional<SootMethod> findMain(SootClass klass) {
        return klass.getMethods().stream()
            .filter(m -> m.isPublic()
                && m.isStatic()
                && "main".equals(m.getName())
                && m.getParameterCount() == 1
                && "java.lang.String[]".equals(m.getParameterType(0).toString())
                && "void".equals(m.getReturnType().toString()))
            .findFirst();
    }

    private static boolean isConstructorOrInitializer(SootMethod m) {
        String name = m.getName();
        return "<init>".equals(name) || "<clinit>".equals(name);
    }
}
